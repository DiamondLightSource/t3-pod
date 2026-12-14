# Installation

On a Linux x86-64 host with rootless Podman, Python 3.11 or later and
iproute2, install the launcher from a trusted checkout.

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
uv tool install .
t3-pod --version
t3-pod build
```

Start from a separate disposable folder. Chromium or Chrome is required
for the desktop window. Use the terminal-only mode for a first check.

```bash
cd "$(mktemp -d)"
git init
t3-pod shell
```

In the container shell, run `verify-sandbox`, then `exit`.
