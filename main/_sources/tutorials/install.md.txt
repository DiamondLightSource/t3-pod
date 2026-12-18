# Install t3-pod

You need:

- an x86-64 or [experimental ARM64](arm64-status) Linux desktop with rootless
  Podman, iproute2 and [uv](https://docs.astral.sh/uv/). At DLS, see
  [Use t3-pod at DLS](../how-to/use-at-dls.md) first
- Chrome or Chromium ([how to install it](../how-to/install-browser.md))

Run these in a **host terminal**:

```bash
uv tool install t3-pod
t3-pod --version
```

If `t3-pod` isn't found, run `uv tool update-shell` and open a new terminal.

`tp` is installed as a short name for `t3-pod`: `tp verify` is `t3-pod verify`.

Next: [Start your first Claude session](try-it.md).
