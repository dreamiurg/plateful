# The same checks as CI (.github/workflows/ci.yml)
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

complexity:
	uvx lizard==1.26.0 -l python -C 15 -L 60 -a 5 -w -i 11 src/plateful

sast:
	uvx semgrep==1.186.0 scan --config auto --error .

check: lint typecheck complexity sast
ci: check coverage
