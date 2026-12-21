.PHONY: run test lint check

run:
	./bin/nix-shelf

test:
	PYTHONPATH=src:. python3 -m unittest discover -s tests -v

lint:
	python3 -m compileall -q src ui tests
	@command -v ruff >/dev/null 2>&1 && ruff check src ui tests || echo "ruff not installed, skipped"

check: lint test
	nix flake check
