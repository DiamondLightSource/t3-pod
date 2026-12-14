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
## Trusted developer images

For a project like ibek, build the dedicated image first with `t3-pod build`.
In the project root, create a separate **.devcontainer/t3-pod.json** containing
exactly this build selection in strict JSON.

```json
{"build": {"dockerfile": "../Dockerfile", "target": "developer"}}
```

The project **Dockerfile** can use the ibek developer stage, for example

```dockerfile
FROM ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute AS developer
RUN apt-get update -y && apt-get install -y --no-install-recommends \
    graphviz \
    && apt-get dist-clean
```

Only this base and `docker.io/library/ubuntu:26.04` are supported. Use the
literal FROM syntax above and simple shell RUN lines in one stage. Comments
and backslash continuations are supported. COPY, ADD, build arguments,
RUN flags, heredocs, extra stages and linked input files are unsupported.
The build context contains only the generated recipe and packaged launcher
assets. The standard editor devcontainer.json is never loaded. Keep lifecycle
hooks, features, remote environment, host networking, devices and mounts out
of the build selection. Set up dependencies such as a workspace venv manually
inside the sandbox. There is no shared cache or parent workspace mount.

Review the project Dockerfile and trust both local images before proceeding.
The first build command stops for review and prints a digest. Check the
reported image IDs and network mode, then substitute that digest below.

```bash
podman pull ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute
t3-pod build --devcontainer --build-network
t3-pod build --devcontainer --build-network --trust-stage SHA256
t3-pod shell --devcontainer --isolated --no-gh-auth
verify-sandbox
```

Developer builds require local images and disable proxy inheritance.
Without `--build-network`, build steps run offline and usually need cached
layers for apt. The flag grants **unfiltered outbound access**, potentially
including LAN services, through Podman's private network for the build only.
Runtime HTTPS rules do not apply to builds. The approval covers the effective
developer instructions, local image IDs and network mode. It cannot pin
downloads or make arbitrary RUN code trustworthy. Never put secrets in a
recipe. Build only on a trusted host without automatic secret mounts.

Use `--devcontainer` with shell or start to select the last successful
developer image for this project path. Rebuild explicitly after changes or
replacing a checkout. Launch never builds. Omitting the flag uses the
dedicated image. Both share project state and the same runtime checks.
The developer image can read everything granted at launch, including
default shared provider homes and any optional profile .env. Keep
`--isolated --no-gh-auth` for a first check. No host provider files are
needed to build. Runtime still uses mapped UID/GID 1000, read-only system
files, inspected mounts and a disconnected network with the HTTPS broker.
