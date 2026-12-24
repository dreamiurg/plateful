# Plateful Quick: agent brief

The free command-line packer for Bambu Studio projects. How to use it: [README.md](README.md).

- `make ci` runs the checks CI runs. Run it before a PR, and never lower a gate to get green.
- This repository is public. Nothing private goes into code, docs, issues, commits or pull requests.
- `main` takes pull requests only, squashed, with "Required Checks" and "dependency-review" green.
- A merge that touches `src/plateful/**`, `pyproject.toml` or `LICENSE` releases to PyPI by itself, and the commit type
  sets the version (`fix:` patch, `feat:` minor, `!` major). Group refactors into one PR; docs and CI changes release
  nothing.
- A change to packing must keep every plate count, or say in the PR which ones change and why.
- Tests that need Bambu Studio skip themselves when it is not installed.
