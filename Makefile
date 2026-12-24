# CI (.github/workflows/ci.yml) runs these targets, except its tests, which also write a coverage report
.PHONY: lint typecheck test coverage complexity sast check ci

lint:
	uv run --frozen ruff check .
	uv run --frozen ruff format --check .

typecheck:
	uv run --frozen mypy

test:
	uv run --frozen pytest -q

coverage:
	uv run --frozen pytest -q --cov --cov-report=term

# Prints every function over CCN 15, 60 lines or 5 parameters. shortcut: -i passes while there are at most
# that many offenders (today's count), so it only fails on new ones; lower it as functions get split.
complexity:
	uvx lizard==1.26.0 -l python -C 15 -L 60 -a 5 -w -i 8 src/plateful

sast:
	uvx semgrep==1.186.0 scan --config auto --error .

check: lint typecheck complexity sast
ci: check coverage
