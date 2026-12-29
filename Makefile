.PHONY: hooks test check

hooks:
	git config core.hooksPath .githooks

test:
	python3 -m unittest discover -s tests -v

check:
	python3 scripts/check_no_ai_traces.py --history --tree
