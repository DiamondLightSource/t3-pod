# Build or upgrade the workspace image

For the published release, start with [](../tutorials/try-it.md).
For local builds use Linux with rootless Podman, iproute2 and uv.
See [](run-container.md) for how the launcher selects a release image.

## Build locally

For development versions or if the image pull fails, run
this on the host with the installed launcher. The build needs network
access for uncached dependencies.

```bash
t3-pod build
```

To install from a trusted checkout instead of PyPI:

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
uv tool install .
t3-pod --version
t3-pod build
```

The build selects T3 Code, Codex and Claude Code for the Ubuntu image's
architecture and checks each SHA-256 digest before installation.

(arm64-status)=

## ARM64 status

ARM64 is experimental. On native ARM64 and x86-64 runners, CI builds the
image, checks the tool versions, starts the T3 server, runs a Claude Code
turn against a local fixture and loads a page in the sandboxed preview
browser.

These are untested on ARM64:

- launching a workspace with t3-pod and Podman, including its hardening,
  brokers and `t3-pod verify`
- the T3 window on an ARM64 desktop
- a Codex turn, or any provider login

Project devcontainers are supported [only on x86-64](devcontainer.md).

## Install a wheel and choose the workspace image

For a trusted local wheel, replace the example path below with its actual
absolute path. Keep the installed launcher outside writable projects.

```bash
uv tool install /path/to/t3_pod-VERSION-py3-none-any.whl
t3-pod --version
t3-pod build
```

For a released version, the first launch can pull the image instead.
No registry image or published wheel is required to build locally.

## Upgrade

Before upgrading, close workspace windows and exit attached shells, or
run `t3-pod stop` for each running project.

If you pinned an exact beta version, run `uv tool install --force t3-pod`
once to remove the pin and install the latest stable release.
For regular upgrades, run `uv tool upgrade t3-pod`.
Check `t3-pod --version`. The next launch pulls the matching image.

For a local build, install the new wheel with `uv tool install --force /path/to/new.whl` using the real
wheel filename, check `t3-pod --version`, then repeat the build with that
launcher, or let the next launch pull the new release. For checkout
installs, update the trusted checkout and repeat
`uv tool install --force .` and `t3-pod build`. Rebuild after
editing image files even if the checkout version has not changed.
The previous `localhost/t3-pod:dev` image is ignored. Project state and
provider profiles are separate from images.

## Reproduce the wheel

Use a clean checkout with full Git history and tags, the same Python and
uv versions, and the build constraints in `pyproject.toml`.

```bash
export SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct)
uv build
uv build --out-dir "$(pwd)/build/repeat"
cmp dist/*.whl build/repeat/*.whl
```

CI compares the wheels, checks the installed commands and image files and
builds the workspace from the installation. The image is versioned but its
Ubuntu base and apt packages can change between builds. For release tags,
CI also builds the `runtime` stage of the root `Dockerfile` and pushes it
to `ghcr.io/diamondlightsource/t3-pod` (see [](run-container.md)).
In the repository the bundled `Containerfile` is a symbolic link to the
root `Dockerfile`, and the sdist and wheel contain it as a regular file,
so both images use the same recipe.
