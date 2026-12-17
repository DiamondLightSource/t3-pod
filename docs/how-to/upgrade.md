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

Your files, T3 threads, launch options and agent logins are kept. Packages you
installed with `apt` are not, so install them again.

If you installed an exact version, such as a beta, `uv tool upgrade` stays on
it. Run `uv tool install --force t3-pod` once to move to the latest stable
release.

For a wheel or checkout, see
[Build and install from source](upgrade-from-source).
