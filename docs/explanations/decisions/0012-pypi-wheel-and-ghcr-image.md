# 12. Distribute a Python launcher on PyPI and a version-matched image on GHCR

Date: 2026-12-14 to 2026-12-17 (PR #19, PR #32, PR #46, PR #107)

## Status

Accepted

## Context

The first version ran from a git checkout and built the image locally.
claude-sandbox moved to a PyPI wheel as its front door
([claude-sandbox ADR 23](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0023-pypi-front-door.md))
and to a Python implementation
([claude-sandbox ADR 26](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0026-python-implementation.md)).
t3-pod was written in Python from the start.

## Decision

- The launcher is a Python wheel on PyPI, installed with
  `uv tool install t3-pod`. Its only runtime dependency is a Node wheel to
  run the pinned devcontainer CLI. Keyring access runs under the distro's
  own Python, so it works with RHEL 8's Python 3.6.
- The workspace image is `ghcr.io/diamondlightsource/t3-pod:<version>`,
  matched to the wheel's version. It is built from the runtime stage of the
  root Dockerfile, so CI and `t3-pod build` use one recipe (PR #32).
- A release launch pulls a missing image and checks its version label.
  `t3-pod pull` was dropped (PR #46). Development versions build locally.
- The image is built and tested natively on x86-64 and ARM64. Both are
  tagged as one image only after both pass, and the release is published
  only then (PR #107).

## Consequences

- Installing a release trusts one publisher for both the wheel and the
  image.
- The launcher and image cannot drift apart within a release.
- ARM64 launches are untested beyond CI's image checks.
- See [](../../how-to/installation.md) and [](../../how-to/upgrade.md).
