# Releasing QuantDeck to PyPI

Nothing has been uploaded. The name `quantdeck` was free on PyPI when checked (2026-12-11).
These steps need the owner's approval and the owner's own PyPI account.

## Checked already (on branch `feat/robustness-costs-release`)

- `python -m build` makes `quantdeck-0.2.0.tar.gz` and `quantdeck-0.2.0-py3-none-any.whl`.
- `twine check dist/*` passes for both.
- The sdist only contains QuantDeck's own files (explicit include list in `pyproject.toml`).
  The Binance BTC sample CSV is left out on purpose (see `examples/data/PROVENANCE.md`);
  the tests that need it skip when it is missing.
- The wheel installs into a clean environment, imports, and the `quantdeck` command runs.

## Steps for the owner

1. Merge the pull request and pull `main`.
2. Create accounts (you, not an automated agent): https://pypi.org and https://test.pypi.org.
   Turn on two-factor authentication.
3. Recommended: set up a "Trusted Publisher" on PyPI for the GitHub repository, so no
   API token ever has to be stored. Otherwise create a project-scoped API token and keep it
   out of the repository.
4. Build fresh from a clean checkout:
   ```bash
   python -m pip install --upgrade build twine
   rm -rf dist && python -m build && twine check dist/*
   ```
5. Dry run on TestPyPI, then install from it in a new virtual environment:
   ```bash
   twine upload --repository testpypi dist/*
   pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ quantdeck==0.2.0
   ```
6. Real upload: `twine upload dist/*`
7. Tag and date the release: change "0.2.0 (unreleased)" in `CHANGELOG.md` to the date,
   then `git tag v0.2.0 && git push origin v0.2.0`.

A PyPI version number can never be reused, even after deleting it, so check step 5 first.
