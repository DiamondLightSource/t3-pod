# Use a project's devcontainer

In a [python-copier-template](https://github.com/DiamondLightSource/python-copier-template)
project:

```bash
cd your_project_folder
t3-pod --devcontainer
```

Approve the host commands and build, then the access summary. The first launch
builds the image, so it takes a while.

t3-pod runs its own instance of the devcontainer, with the same tools you get in
VS Code. You can have VS Code open on the same project at the same time: its
devcontainer is a separate instance.

The container is kept between launches, so `apt` installs and the virtual
environment survive. t3-pod asks again, and rebuilds, when the Dockerfile or
`.devcontainer/` changes. `t3-pod reset` forces a fresh build. It removes the
container, with anything installed in it, and the saved launch options. Your T3
threads, project files, devcontainer caches and agent logins are kept.

Details: [Launch a project's devcontainer](../how-to/devcontainer.md).
