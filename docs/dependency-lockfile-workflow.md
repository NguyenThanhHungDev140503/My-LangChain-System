# Dependency Lockfile Workflow

This project uses [pip-tools](https://github.com/jazzband/pip-tools) for
reproducible dependency resolution with hash verification.

## Tooling

- `pip-tools==7.4.1` is pinned in the `dev` extras group in `pyproject.toml`.
- `pip-compile` resolves the abstract `pyproject.toml` dependencies into
  `requirements.txt` with pinned versions for the runtime tree.
- `requirements-dev.txt` pins `pip-tools`, the `dev` extras, and the runtime
  lockfile as a constraint source so dev installs stay reproducible.

## Generating lockfiles

From the repository root, with the project virtualenv active:

```bash
# Pin pip-tools itself first (used to compile everything else)
pip-compile --generate-hashes --output-file=requirements-dev.txt \
    pyproject.toml --extra dev --strip-extras

# Pin runtime dependencies against the dev lockfile so versions stay in sync
pip-compile --generate-hashes --output-file=requirements.txt \
    pyproject.toml --strip-extras
```

`--generate-hashes` emits SHA-256 hashes for every resolved distribution so
production installs can use `pip install --require-hashes`.

## Installing from lockfiles

```bash
# Reproducible dev install (includes runtime + dev tooling)
pip install --require-hashes -r requirements-dev.txt

# Runtime-only install (deployments, CI builds)
pip install --require-hashes -r requirements.txt
```

## Upgrading dependencies

1. Bump the version in `pyproject.toml`.
2. Re-run the `pip-compile` commands above.
3. Review the diff in `requirements*.txt` and commit both lockfiles together.

## Why hashes

Hash verification prevents supply-chain substitution: a compromised mirror
serving a tampered wheel fails `pip install --require-hashes` instead of
silently installing the wrong code into the orchestrator service.
