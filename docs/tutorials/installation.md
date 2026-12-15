# Installation

On an x86-64 or ARM64 Linux host with rootless Podman, iproute2 and uv,
which supplies Python 3.11 or later, install the launcher from PyPI and
provide the workspace image for its version.

```bash
uv tool install t3-pod
t3-pod --version
t3-pod pull
```

`t3-pod pull` is the normal path for a released launcher. It explicitly
downloads `ghcr.io/diamondlightsource/t3-pod:VERSION` for the installed
version, which CI publishes for each release tag. Only use this if you
trust the publisher. The OCI version label checks compatibility, not
authenticity. Published images are x86-64 only, so use `t3-pod build`
on ARM64. Development and local versions also require `t3-pod build`.
If you prefer not to trust a registry image, or no image exists for
your version, build it locally from the files bundled with the launcher
instead.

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

As above, `t3-pod pull` can replace the build for a released version.
No registry image or published wheel is required to build locally.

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
Ubuntu base and apt packages can change between builds. For release tags,
CI also builds the `runtime` stage of the root `Dockerfile` and pushes it
to `ghcr.io/diamondlightsource/t3-pod` (see [](../how-to/run-container.md)).
In the repository the bundled `Containerfile` is a symbolic link to the
root `Dockerfile`, and the sdist and wheel contain it as a regular file,
so both images use the same recipe.

## Trusted offline developer images

First run `t3-pod build` to provision the dedicated image. That separate
build downloads packages and tools using the launcher's own recipe.
The project build below inherits T3, Codex, Claude and the sandbox policy
from that local image. Install Buildah with access to the same rootless image
store as Podman. The launcher checks the pinned image's Docker configuration
with `buildah inspect` and rejects inherited ONBUILD triggers and unverifiable
metadata. It explicitly selects rootless build isolation.

Project builds run offline with no pulls, host proxy forwarding
or layer cache reuse. The only context file is the generated Containerfile.

In your project, create **.devcontainer/t3-pod.json** with this strict JSON.

```json
{"build": {"dockerfile": "Dockerfile.t3-pod", "target": "developer"}}
```

Create **.devcontainer/Dockerfile.t3-pod** alongside it. This example needs
only tools included in the dedicated image for your architecture. Replace
`VERSION` with the output of `t3-pod --version`, changing any `+` to `_`.
The launcher verifies the installed version label on the selected base,
the built project image and the image selected for launch.

```dockerfile
FROM localhost/t3-pod:VERSION AS developer
RUN python3 -m venv /opt/project && \
    ln -s /opt/project/bin/python /usr/local/bin/project-python
```

From the project root, run the first command. It stops for review and prints
the exact generated Containerfile followed by its SHA256 digest. Read the
printed instructions, including the pinned FROM image ID, before substituting
the digest in the second command. The source files can change after review.
Only approve trusted code. RUN steps have
root access inside the rootless build and can change the tools that later
see your workspace and provider files.

```bash
t3-pod build --devcontainer
t3-pod build --devcontainer --trust-stage SHA256
t3-pod shell --devcontainer --isolated --no-gh-auth
project-python --version
verify-sandbox
```

The approval covers the generated recipe including the resolved base ID.
A changed recipe or base requires fresh approval. Build only on a trusted
host without automatic secret mounts. Never embed secrets in recipes or
base images.

### Supported subset and ibek

The other accepted dockerfile value is `../Dockerfile`, selecting the
project root Dockerfile. Use one literal FROM line as shown above and
simple shell RUN instructions. Use printable ASCII with LF line endings in
both input files. Tabs, terminal controls and Unicode are rejected so the
printed recipe remains readable. Comments and backslash continuations are
supported. COPY, ADD, build arguments, RUN flags, heredocs, linked inputs
and extra stages are unsupported. The editor devcontainer.json is never
loaded. Keep hooks, features, host networking, devices and mounts out of
the build selection. There is no shared cache or parent workspace mount.

ibek's original developer stage uses a different Ubuntu base and downloads
Graphviz with apt. It cannot run unchanged offline. Keep the editor files
intact and use the separate files above. If your team has provisioned a
trusted local extension of the current dedicated image containing Graphviz
and uv, the alternate recipe can look like this.

```dockerfile
FROM localhost/t3-pod-base:ibek AS developer
RUN dot -V && uv --version
```

Extensions must use `localhost/t3-pod-base:TAG` and retain the dedicated
image's filesystem layers in order. After updating the dedicated image,
rebuild any extensions first, then review and rebuild every project image,
including projects based directly on the dedicated image. Existing project
images continue using the old tools and policy until rebuilt. Review the
whole extension including its environment and installed tools. The extension
must preserve the dedicated version label. Layer ancestry and labels alone
cannot establish trust. No project build can opt into network access for package installs.

Use `--devcontainer` with shell or start to select the last successful
developer image for this project path and launcher version. Update the FROM
tag on launcher upgrades. Rebuild explicitly after changes or
replacing a checkout. Launch never builds. Omitting the flag uses the
dedicated image. Both share project state and runtime controls, including
mapped UID/GID 1000, inspected mounts, read-only system files and brokered
HTTPS. The default profile shares writable provider homes and any optional
profile .env is mounted read-only. Keep `--isolated --no-gh-auth` for a
first check.

Developer launches support the usual `--mount`, `--mount-rw`, HTTPS policy
and explicit TCP controls. The CLI rejects `--devcontainer --live-tools`
because package downloads require the dedicated image as a trusted helper.
Preinstall required tools in the trusted base instead.
