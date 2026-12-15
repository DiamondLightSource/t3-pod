# Add live Ubuntu tools

On amd64, opt in at launch to add `tree` or `hello` without restarting T3.
Live tools are unavailable on ARM64 because the configured Ubuntu archives
serve amd64 packages. Other workspace features still support ARM64.
Run the second command in another **host** terminal for the same project.

```bash
t3-pod shell --project "$project" --isolated --no-gh-auth --live-tools
t3-pod install tree --project "$project"
```

Run `tree --version` in the existing workspace. The launcher appends
`/opt/live-bin` to PATH and mounts it read-only. Each session starts empty.
Normal shutdown removes the tools. A crash can leave files under host state.
Copies made in the project or persistent volumes survive.

## How tools are fetched

The host downloads each tool in a fresh, unprivileged helper using the
session image, without project, provider, GitHub or T3 mounts. A dedicated
HTTPS broker allows only `archive.ubuntu.com` and `security.ubuntu.com`.
Both names must be permitted at launch and by the current
[HTTPS policy](https-policy.md).
Withdrawing a name closes its open tunnels and blocks new installations
until access returns. Existing tools remain available. The helper receives
only its archive socket and has no access to TCP grants, extra mounts or
host controls. APT checks Ubuntu
archive signatures and package hashes for Resolute, updates and security.
Versions can change. Only the requested executable is published. Running
it gives it access to everything the workspace user can read or change.

Full APT installs can run maintainer scripts as root and change system
libraries, policy or verification tools. This mode skips scripts, dependency
installation, package registration and upgrades. It supports only these two
standalone commands using libraries already in the image. For other packages,
review the package and its dependencies and rebuild the image.
