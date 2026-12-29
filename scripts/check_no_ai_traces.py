#!/usr/bin/env python3
"""Reject AI agent collaboration traces in git commits, hooks, and CI."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

AI_AGENT_TOKENS = (
    r"claude",
    r"anthropic",
    r"openai",
    r"codex",
    r"chatgpt",
    r"gemini",
    r"antigravity",
    r"copilot",
    r"cursor",
    r"windsurf",
    r"aider",
    r"cline",
    r"devin",
    r"qodo",
    r"tabnine",
    r"sourcegraph\s+cody",
    r"cubic-dev-ai",
    r"ai[\s_-]?agent",
    r"coding[\s_-]?agent",
)

AI_EMAIL_DOMAINS = (
    r"noreply@anthropic\.com",
    r"noreply@openai\.com",
    r"copilot@github\.com",
    r"@anthropic\.com",
    r"@openai\.com",
    r"gemini-code-assist",
)

AGENT_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:" + "|".join(AI_AGENT_TOKENS) + r")(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
EMAIL_RE = re.compile("|".join(AI_EMAIL_DOMAINS), re.IGNORECASE)
BOT_RE = re.compile(r"\[bot\]|\bbot@", re.IGNORECASE)

TRAILER_RE = re.compile(
    r"^\s*(?:co-authored-by|signed-off-by|authored-by|reviewed-by|assisted-by|"
    r"generated-by|helped-by|suggested-by)\s*:\s*(.+)$",
    re.IGNORECASE,
)

FOOTER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "AI generator attribution",
        re.compile(
            r"\bgenerated\s+(?:with|by)\b[^\n]*(?:"
            + "|".join(AI_AGENT_TOKENS)
            + r"|\bai\b|\bllm\b|\bagent\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "AI authorship phrase",
        re.compile(
            r"\b(?:written|authored|created|edited|assisted)\s+by\s+(?:an?\s+)?"
            r"(?:ai\b|ai\s+agent\b|" + "|".join(AI_AGENT_TOKENS) + r")",
            re.IGNORECASE,
        ),
    ),
    (
        "AI code tool link",
        re.compile(r"https?://(?:www\.)?claude\.(?:ai|com)/code\b", re.IGNORECASE),
    ),
    (
        "AI robot attribution marker",
        re.compile(r"🤖"),
    ),
    (
        "AI vendor noreply address",
        EMAIL_RE,
    ),
)

FORBIDDEN_DIR_NAMES = {
    ".claude",
    ".codex",
    ".agents",
    ".cursor",
    ".windsurf",
    ".cline",
    ".roo",
    ".aider",
}

FORBIDDEN_FILE_NAMES = {
    "claude.md",
    "claude.local.md",
    "agents.md",
    "gemini.md",
    ".cursorrules",
    ".cursorignore",
    ".windsurfrules",
    ".clinerules",
    ".aider.conf.yml",
    ".aider.input.history",
    ".aider.chat.history.md",
    ".aider.tags.cache.v3",
    "copilot-instructions.md",
}

SELF_SKIP_CONTENT_PATHS = {
    "scripts/check_no_ai_traces.py",
    "tests/test_check_no_ai_traces.py",
}


def check_identity(role: str, name: str, email: str) -> list[str]:
    findings: list[str] = []
    combined = f"{name} <{email}>"
    if AGENT_RE.search(name) or AGENT_RE.search(email) or EMAIL_RE.search(email) or BOT_RE.search(combined):
        findings.append(f"{role} identity contains AI/bot trace: {combined}")
    return findings


def check_commit_message(message: str) -> list[str]:
    findings: list[str] = []
    for lineno, raw_line in enumerate(message.splitlines(), start=1):
        if raw_line.startswith("#"):
            continue
        m = TRAILER_RE.match(raw_line)
        if m:
            val = m.group(1)
            if AGENT_RE.search(val) or EMAIL_RE.search(val) or BOT_RE.search(val):
                findings.append(f"line {lineno}: AI attribution trailer: {raw_line.strip()}")
                continue
        for label, rx in FOOTER_PATTERNS:
            if rx.search(raw_line):
                findings.append(f"line {lineno}: {label}: {raw_line.strip()}")
                break
    return findings


def check_path(rel_path: str) -> list[str]:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return []
    findings: list[str] = []
    for part in parts[:-1]:
        if part.lower() in FORBIDDEN_DIR_NAMES:
            findings.append(f"forbidden AI agent directory in path: {norm}")
            return findings
    base = parts[-1].lower()
    if base in FORBIDDEN_FILE_NAMES or base in FORBIDDEN_DIR_NAMES or base.startswith(".aider"):
        findings.append(f"forbidden AI agent file in path: {norm}")
    return findings


def check_blob_content(rel_path: str, raw: bytes) -> list[str]:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    if norm in SELF_SKIP_CONTENT_PATHS or norm.lower().endswith(".pdf"):
        return []
    if b"\x00" in raw:
        return []
    text = raw.decode("utf-8", errors="replace")
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        m = TRAILER_RE.match(line)
        if m:
            val = m.group(1)
            if AGENT_RE.search(val) or EMAIL_RE.search(val) or BOT_RE.search(val):
                findings.append(f"{norm}:{lineno}: AI attribution trailer: {line.strip()}")
                continue
        for label, rx in FOOTER_PATTERNS:
            if rx.search(line):
                findings.append(f"{norm}:{lineno}: {label}: {line.strip()}")
                break
    return findings


def run_git(args: list[str], cwd: Path) -> bytes:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return proc.stdout


def git_config_value(key: str, cwd: Path) -> str:
    proc = subprocess.run(
        ["git", "config", "--get", key],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def check_env_identities(cwd: Path) -> list[str]:
    findings: list[str] = []
    default_name = git_config_value("user.name", cwd)
    default_email = git_config_value("user.email", cwd)
    author_name = os.environ.get("GIT_AUTHOR_NAME", default_name)
    author_email = os.environ.get("GIT_AUTHOR_EMAIL", default_email)
    committer_name = os.environ.get("GIT_COMMITTER_NAME", default_name)
    committer_email = os.environ.get("GIT_COMMITTER_EMAIL", default_email)
    findings.extend(check_identity("author", author_name, author_email))
    findings.extend(check_identity("committer", committer_name, committer_email))
    return findings


def check_history(cwd: Path, rev_range: str | None) -> list[str]:
    rev_args = ["rev-list", rev_range] if rev_range else ["rev-list", "HEAD", "--branches", "--tags"]
    shas = run_git(rev_args, cwd).decode("utf-8").splitlines()
    findings: list[str] = []
    for sha in shas:
        meta = run_git(
            ["show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha],
            cwd,
        ).decode("utf-8", errors="replace")
        an, ae, cn, ce, body = meta.split("\x00", 4)
        short = sha[:8]
        for msg in check_identity("author", an, ae):
            findings.append(f"commit {short}: {msg}")
        for msg in check_identity("committer", cn, ce):
            findings.append(f"commit {short}: {msg}")
        for msg in check_commit_message(body):
            findings.append(f"commit {short}: {msg}")
        changed = run_git(
            ["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha],
            cwd,
        ).decode("utf-8", errors="replace").splitlines()
        for path in changed:
            for msg in check_path(path):
                findings.append(f"commit {short}: {msg}")
    return findings


def check_staged(cwd: Path) -> list[str]:
    findings = check_env_identities(cwd)
    paths = run_git(
        ["diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd,
    ).decode("utf-8", errors="replace").splitlines()
    for path in paths:
        findings.extend(check_path(path))
        raw = run_git(["show", f":{path}"], cwd)
        findings.extend(check_blob_content(path, raw))
    return findings


def check_tree(cwd: Path) -> list[str]:
    findings: list[str] = []
    paths = run_git(["ls-files"], cwd).decode("utf-8", errors="replace").splitlines()
    for path in paths:
        findings.extend(check_path(path))
        full = cwd / path
        if full.is_file():
            findings.extend(check_blob_content(path, full.read_bytes()))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Path to git repository root")
    parser.add_argument("--commit-msg", help="Path to commit message file")
    parser.add_argument("--staged", action="store_true", help="Check staged files and identity")
    parser.add_argument("--tree", action="store_true", help="Check tracked files in repository")
    parser.add_argument(
        "--history",
        nargs="?",
        const="",
        default=None,
        help="Check all commits (or optional rev range)",
    )
    args = parser.parse_args(argv)
    cwd = Path(args.repo).resolve()

    if not any([args.commit_msg, args.staged, args.tree, args.history is not None]):
        parser.error("specify at least one of --commit-msg, --staged, --tree, --history")

    findings: list[str] = []
    if args.commit_msg:
        findings.extend(check_env_identities(cwd))
        msg_text = Path(args.commit_msg).read_text(encoding="utf-8", errors="replace")
        findings.extend(check_commit_message(msg_text))
    if args.staged:
        findings.extend(check_staged(cwd))
    if args.tree:
        findings.extend(check_tree(cwd))
    if args.history is not None:
        findings.extend(check_history(cwd, args.history or None))

    if findings:
        for item in findings:
            print(f"ERROR: {item}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
