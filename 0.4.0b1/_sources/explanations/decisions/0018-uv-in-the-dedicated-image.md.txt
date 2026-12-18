# 18. Put uv in the dedicated image, with pod-only environments

Date: 2026-12-18 (PR #114)

## Status

Accepted

## Context

Users want to run `uv sync` and `uv run tox` on Python projects in the
dedicated image. The project folder is shared with the host
([](../several-projects.md)). A pod-built `.venv` or `.tox` would overwrite
the host's, and the two may differ in Python and platform.

## Decision

- Install `uv` and `uvx`, pinned by tag and digest, in `/opt/uv` on the
  image's `PATH`. Not in `/usr/local/bin`: devcontainers put
  `/t3pod/usr/local/bin` ahead of their own `PATH`, so a uv there would hide
  the project's own.
- Set `UV_PROJECT_ENVIRONMENT=.venv-pod` and `TOX_WORK_DIR=.tox-pod`, so the
  pod's environments sit beside the host's and never replace them.

## Consequences

- Host and pod each keep their own environment in the same folder.
- uv resolves `.venv-pod` against the project root, but tox resolves
  `.tox-pod` against the current folder. Run tox from the project root.
- Devcontainers do not get these settings: image `ENV` does not reach them.
- See [](../../how-to/terminal.md).
