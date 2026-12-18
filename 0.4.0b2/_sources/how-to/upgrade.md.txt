# Upgrade t3-pod

1. Save your work and run `t3-pod stop` in each project with a running
   session.
2. Upgrade on the host:

   ```bash
   uv tool upgrade t3-pod
   t3-pod --version
   ```

   If uv doesn't find a new release, add `--refresh`.
3. Run `t3-pod` in each project. The first launch downloads the matching image
   and recreates the project's container.

Your files, T3 threads, launch options and logins in provider profiles are
kept. Packages you installed with `apt` and logins made with `--isolated` are
not, so install the packages and sign in again.

If you installed an exact version, such as a beta, `uv tool upgrade` stays on
it. Run `uv tool install --force t3-pod` once to move to the latest stable
release.

For a wheel or checkout, see
[Build and install from source](upgrade-from-source).

## What to expect in 0.3.0

As in every upgrade, the first launch of each project recreates its container,
so reinstall any `apt` packages.

Devcontainers whose project mounts terminal-config, as python-copier-template
projects do, now [share that folder](devcontainer.md) and its shell history, as
the dedicated image does, unless you use `--isolated`:

- The first launch **asks you to approve access again**, unless you use
  `--isolated`, because agents can now read and change almost everything in the
  folder.
- With `--isolated`, devcontainers no longer get your shell settings or a saved
  per-project history. With `--config-profile`, both now come from that
  profile's folder, not the default one.
- Starting bash inside another shell in a devcontainer can cut the shared
  history to 2,000 lines.
- If the image adds shell files you don't have, the next launch recreates the
  container once more.
- Old per-project history isn't merged. It stays in `t3-pod-history/<key>` in
  `~/.config/terminal-config`.

Also new:

- The dedicated image has uv. `uv sync` keeps the container's environment in
  `.venv-pod`, and tox its own in `.tox-pod`, so your host's `.venv` and `.tox`
  are left alone. See [Python projects](python-projects).
- `tp` is installed as a short name for `t3-pod`.
- A missing Chrome or Chromium now points to
  [how to install one](install-browser.md), including in your home folder.
- The T3 window stays open when Podman is slow to answer. Before, it could
  close and end the session, stopping its agents.
- TCP grants and port forwards are kept when Podman doesn't answer. Before, the
  session could drop them all. You can still revoke them, but
  [can't add any](tcp-live-grants) until it answers.
- If restarting a kept container fails, t3-pod keeps it and its `apt` packages,
  unless it fails the safety checks. If it keeps failing, `t3-pod reset` removes
  it.
- The bundled guidance now tells agents to send GitHub writes through
  [your grants](github-access.md), because T3's own tools can't use them. Claude
  now gets this guidance in devcontainers too.
- The dedicated image is published for ARM64 too, so you no longer need to build
  it. ARM64 is [still experimental](arm64-status): nobody has tried a real
  launch or the T3 window on an ARM64 machine.

## What to expect in 0.2.1

The first launch of each project that uses the dedicated image:

- **recreates the container** once, so reinstall any `apt` packages
- **asks you to approve access again**, because agents can now read and change
  [almost everything in your terminal-config folder](provider-profiles.md),
  including shell history
- downloads a larger image, by about 550 MB unpacked, mostly for the preview
  browser

New in the dedicated image:

- [your own shell, prompt and shared history](shell-settings) in T3's
  terminals and `t3-pod shell`
- T3's [preview browser](preview-browser.md)

## What to expect in 0.2.0

- `t3-pod status` [shows everything a project can reach](project-status).
- `glab-auth --internal` [finds and pins a private GitLab address](self-managed-gitlab).
- `appearance.toml` can share [many more T3 settings](appearance.md).
- Devcontainers can mount folders from `/run/user/UID` on hosts where Podman
  keeps its files there, such as DLS RHEL 8 workstations.
- Accented text no longer garbles the prompt in the dedicated image.
- `gh pr` and other commands missing from the bundled `gh` say what to use
  instead.
- `t3-pod https` prints `Fully open: any public host on port 443` and
  `All destinations denied`. Update any script that matches the old
  `Public IPv4 hosts` or `Deny all`.
