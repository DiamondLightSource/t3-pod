# Share another host folder

The container sees only your project folder. To share another folder, add it
when you launch:

```bash
cd your_project_folder
t3-pod --mount ~/reference-data --mount-rw ~/results
```

Agents can read `/mnt/reference-data` and read and change `/mnt/results`.
Review the paths in the access summary before you answer `y`.

A folder with other filesystems mounted inside it, such as automounted shares,
is refused. Mount the subfolder you need instead.

t3-pod remembers the mounts for the project. To drop them, launch with the
options you want instead, or run `t3-pod reset`.

Details: [Mount extra files and directories](../how-to/mount-extra-paths.md).
