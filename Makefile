.PHONY: hooks test check pdf

CHROME ?= $(shell command -v google-chrome || command -v chromium || command -v chromium-browser)

hooks:
	git config core.hooksPath .githooks

test:
	python3 -m unittest discover -s tests -v

check:
	python3 scripts/check_no_ai_traces.py --history --tree

pdf:
	"$(CHROME)" --headless --disable-gpu --no-sandbox --no-pdf-header-footer --print-to-pdf=Yu-Yang_Ye_Resume.pdf "file://$(CURDIR)/resume.html"
