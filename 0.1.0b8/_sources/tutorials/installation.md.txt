# Installation

On an x86-64 or ARM64 Linux host with rootless Podman, iproute2 and uv,
which supplies Python 3.11 or later, install the launcher from PyPI.

```bash
uv tool install t3-pod
t3-pod --version
```

If no local image exists for a released launcher, the first launch pulls
`ghcr.io/diamondlightsource/t3-pod:VERSION` for the installed version.
CI publishes it for each release tag, so installing that version from
PyPI already trusts the same publisher.
The OCI version label checks compatibility, not authenticity. Published
images are x86-64 only, so use `t3-pod build` on ARM64. Development and
local versions also require `t3-pod build`. If you prefer not to trust
a registry image, or no image exists for your version, build it locally
from the files bundled with the launcher before the first launch.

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
architecture and checks each SHA-256 digest before installation. ARM64
is experimental. The three tools passed version checks under QEMU, but
the full workspace and browser still need testing on an ARM64 host.

Start from a separate disposable folder. Chromium or Chrome is required
for the desktop window. Use the terminal-only mode for a first check.

```bash
cd "$(mktemp -d)"
git init
t3-pod shell --isolated --no-gh-auth
```

In the container shell, run `verify-sandbox`, then `exit`.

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

The build, or the pull at launch, tags `localhost/t3-pod:VERSION` (with
`+` encoded as `_`). Launch checks the version label and uses the
inspected image ID. It pulls only when that image is missing and the
version is a release, and never builds automatically. If the pull fails
or the version differs, run `t3-pod build` to use the bundled files. The
build needs network access for uncached dependencies.

## Upgrade

Before upgrading, close workspace windows and exit attached shells, or
run `t3-pod stop` for each running project. Install the
new wheel with `uv tool install --force /path/to/new.whl` using the real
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
to `ghcr.io/diamondlightsource/t3-pod` (see [](../how-to/run-container.md)).
In the repository the bundled `Containerfile` is a symbolic link to the
root `Dockerfile`, and the sdist and wheel contain it as a regular file,
so both images use the same recipe.

## Project devcontainers

In a project with `.devcontainer/devcontainer.json`, t3-pod offers to
launch that devcontainer with the same hardening instead of the dedicated
image. This needs the installed package (not the bare `./t3-pod` checkout
script), because it runs the devcontainer CLI on the Node from the
`nodejs-wheel-binaries` dependency. The CLI, version 0.92.0, is downloaded
from npm on first use, checked against a pinned SHA-256 and cached in
`~/.cache/t3-pod`. The workspace image for the installed version (built
with `t3-pod build` or pulled at launch) is still required, because it
supplies T3, Codex and Claude. See [](../how-to/devcontainer.md).
