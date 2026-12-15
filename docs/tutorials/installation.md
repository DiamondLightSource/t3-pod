# Installation

On an x86-64 or ARM64 Linux host with rootless Podman, Python 3.11 or later and
iproute2, install the launcher from a trusted checkout.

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

When a matching release image is available, you can use `t3-pod pull`
instead of building. This explicitly downloads
`ghcr.io/diamondlightsource/t3-pod:VERSION` for the installed version.
Only use this if you trust the publisher. The OCI version label checks
compatibility, not authenticity. Development and local versions require
`t3-pod build`. No registry image or published wheel is required.

Both commands select `localhost/t3-pod:VERSION` (with `+` encoded as `_`).
Launch checks the version label again and uses the inspected image ID.
It never pulls or builds automatically. If the image is missing, the
pull fails or the version differs, run `t3-pod build` to use the bundled
files. The build needs network access for uncached dependencies.

## Upgrade

Exit running workspace shells before changing the launcher. Install the
new wheel with `uv tool install --force /path/to/new.whl` using the real
wheel filename, check `t3-pod --version`, then repeat the build or pull
step with that launcher. For checkout installs, update the trusted checkout
and repeat `uv tool install --force .` and `t3-pod build`. Rebuild after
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
Ubuntu base and apt packages can change between builds. CI does not push
the image.
