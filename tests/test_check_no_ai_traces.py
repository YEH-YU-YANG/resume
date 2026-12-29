"""Unit and end-to-end hook tests for scripts/check_no_ai_traces.py."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_no_ai_traces as guard  # noqa: E402


class TestCheckNoAiTraces(unittest.TestCase):
    def test_clean_commit_message_passes(self) -> None:
        msg = "Update resume layout and spacing\n\nKeep the summary to two lines.\n"
        self.assertEqual(guard.check_commit_message(msg), [])

    def test_blocks_claude_co_author_trailer(self) -> None:
        msg = "Add resume PDF\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
        findings = guard.check_commit_message(msg)
        self.assertTrue(findings)

    def test_blocks_other_agent_trailers(self) -> None:
        bad_messages = [
            "Fix typo\n\nCo-Authored-By: OpenAI Codex <noreply@openai.com>\n",
            "Fix typo\n\nCo-Authored-By: GitHub Copilot <copilot@github.com>\n",
            "Fix typo\n\nSigned-off-by: Gemini Agent <gemini@google.com>\n",
            "Fix typo\n\nAssisted-by: Cursor\n",
            "Fix typo\n\nGenerated-by: Antigravity\n",
        ]
        for msg in bad_messages:
            with self.subTest(msg=msg):
                self.assertTrue(guard.check_commit_message(msg))

    def test_blocks_ai_footer_lines(self) -> None:
        bad_messages = [
            "Update PDF\n\nGenerated with [Claude Code](https://claude.ai/code)\n",
            "Update PDF\n\n🤖 Generated with AI\n",
            "Update PDF\n\nWritten by ChatGPT\n",
        ]
        for msg in bad_messages:
            with self.subTest(msg=msg):
                self.assertTrue(guard.check_commit_message(msg))

    def test_blocks_ai_author_or_committer_identity(self) -> None:
        self.assertTrue(guard.check_identity("author", "Claude", "dev@example.com"))
        self.assertTrue(guard.check_identity("committer", "User", "noreply@anthropic.com"))
        self.assertTrue(guard.check_identity("author", "helper[bot]", "123@users.noreply.github.com"))
        self.assertEqual(
            guard.check_identity("author", "YEH-YU-YANG", "92087033+YEH-YU-YANG@users.noreply.github.com"),
            [],
        )

    def test_blocks_forbidden_agent_paths(self) -> None:
        for bad in (
            ".claude/settings.json",
            ".codex/config.toml",
            ".agents/skills/foo/SKILL.md",
            ".cursorrules",
            "CLAUDE.md",
            "AGENTS.md",
            "GEMINI.md",
            ".github/copilot-instructions.md",
        ):
            with self.subTest(path=bad):
                self.assertTrue(guard.check_path(bad))
        self.assertEqual(guard.check_path("Yu-Yang_Ye_Resume.pdf"), [])
        self.assertEqual(guard.check_path("scripts/check_no_ai_traces.py"), [])

    def test_blocks_ai_markers_in_text_files_but_skips_pdf(self) -> None:
        self.assertTrue(
            guard.check_blob_content(
                "notes.md",
                b"Co-Authored-By: Claude <noreply@anthropic.com>\n",
            )
        )
        self.assertEqual(
            guard.check_blob_content(
                "Yu-Yang_Ye_Resume.pdf",
                b"%PDF-1.4\nClaude Code\n",
            ),
            [],
        )

    def test_git_hooks_block_bad_commits_and_allow_clean_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            env = os.environ.copy()
            env.update(
                {
                    "GIT_AUTHOR_NAME": "YEH-YU-YANG",
                    "GIT_AUTHOR_EMAIL": "92087033+YEH-YU-YANG@users.noreply.github.com",
                    "GIT_COMMITTER_NAME": "YEH-YU-YANG",
                    "GIT_COMMITTER_EMAIL": "92087033+YEH-YU-YANG@users.noreply.github.com",
                }
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
            shutil.copytree(REPO_ROOT / "scripts", repo / "scripts")
            shutil.copytree(REPO_ROOT / ".githooks", repo / ".githooks")
            subprocess.run(
                ["git", "config", "core.hooksPath", ".githooks"],
                cwd=repo,
                check=True,
                env=env,
            )

            # 1. Clean commit succeeds.
            (repo / "hello.txt").write_text("clean content\n", encoding="utf-8")
            subprocess.run(["git", "add", "hello.txt"], cwd=repo, check=True, env=env)
            ok = subprocess.run(
                ["git", "commit", "-m", "Add clean file"],
                cwd=repo,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)

            # 2. Commit with AI Co-Authored-By is rejected by commit-msg hook.
            (repo / "hello.txt").write_text("clean content 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "hello.txt"], cwd=repo, check=True, env=env)
            bad_msg = subprocess.run(
                [
                    "git",
                    "commit",
                    "-m",
                    "Update file\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>",
                ],
                cwd=repo,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertNotEqual(bad_msg.returncode, 0)
            self.assertIn("AI attribution trailer", bad_msg.stderr)

            # 3. Staged AI config file is rejected by pre-commit hook.
            (repo / "CLAUDE.md").write_text("instructions\n", encoding="utf-8")
            subprocess.run(["git", "add", "CLAUDE.md"], cwd=repo, check=True, env=env)
            bad_file = subprocess.run(
                ["git", "commit", "-m", "Add notes"],
                cwd=repo,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertNotEqual(bad_file.returncode, 0)
            self.assertIn("forbidden AI agent file", bad_file.stderr)

    def test_current_repository_history_and_tree_are_clean(self) -> None:
        self.assertEqual(guard.check_history(REPO_ROOT, None), [])
        self.assertEqual(guard.check_tree(REPO_ROOT), [])


if __name__ == "__main__":
    unittest.main()
