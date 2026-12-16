# Mount extra files and directories

Repeat `--mount PATH` for read-only access or `--mount-rw PATH` for host
writes with `start` or `shell`. Try this in a host terminal with a disposable project.

```bash
project=$(mktemp -d)
fixtures=$(mktemp -d)
mkdir "$fixtures/reference data" "$fixtures/results"
echo example > "$fixtures/notes.txt"
t3-pod shell --project "$project" --isolated --no-gh-auth \
  --mount "$fixtures/reference data" --mount "$fixtures/notes.txt" \
  --mount-rw "$fixtures/results"
```

Inside the container, read `/mnt/reference data` and `/mnt/notes.txt`
and write to `/mnt/results`. Review the absolute paths and access modes
before confirming. `--yes` approves all mounts. The next plain launch
mounts them again (see [](remember-launch-options.md)). Restart to pick up
an individually mounted file replaced by a host editor. Removing a mount does not erase copies in persistent state.

## Choose paths

Choose existing, dedicated paths with distinct final names. Keep them
separate from each other, the project, launcher, provider profiles,
environment file and runtime state. Avoid commas, double quotes and
`..` components. The launcher scans directories and rejects symlinks,
hard-linked files and special entries such as sockets. Binds are
non-recursive. Avoid nested filesystems and host bind aliases.

Only share trusted trees that other processes cannot swap or modify
during launch. Checks are point-in-time and cannot prevent host races.
Agents can copy or send readable data over permitted connections and
change writable files on the host. Review outputs before using them.
These flags leave provider sharing and network restrictions unchanged.
