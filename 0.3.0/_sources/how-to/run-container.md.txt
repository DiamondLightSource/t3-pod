# How the workspace image is published

For each release tag, CI publishes the t3-pod workspace image to
[GitHub Container Registry](https://ghcr.io/diamondlightsource/t3-pod)
as `ghcr.io/diamondlightsource/t3-pod:VERSION` and `latest`. Each
tag covers x86-64 and ARM64, and Podman selects the host's architecture.
ARM64 is [experimental](arm64-status).

The image is not meant to be started with `docker run` or `podman run`
directly. The launcher supplies the mounts, user namespace, network
isolation and brokers that make up the workspace. For a released
launcher, the first launch fetches the image that matches it.

The launcher pulls the version tag, checks that its
`org.opencontainers.image.version` label equals the launcher version and
tags it as `localhost/t3-pod:VERSION`, the same name `t3-pod build`
produces. Installing a released launcher already trusts the same
publisher; the label checks compatibility, not authenticity. See
[](installation.md) for building the image locally instead.

## How the image is built

The root `Dockerfile` has two stages. `developer` is the repository's own
devcontainer. `runtime` is the workspace image, built from the files in
`src/t3_pod/image`. In the repository the `Containerfile` in that folder
is a symbolic link to the root `Dockerfile`, and the sdist and wheel
contain it as a regular file. `t3-pod build` builds its `runtime` stage
with the installed folder as the context.

The container CI job builds the `runtime` stage natively for x86-64 and
ARM64 on pull requests, merge groups, pushes to main and release tags, and
runs `tests/image.sh` on each.
Only tag pushes publish. The tags are created after the unit tests and
both image builds pass. The registry image takes its OCI labels, including
the version and source, from the tag and repository.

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
builds the workspace from the installation. The image is versioned, but its
Ubuntu base and apt packages can change between builds.
