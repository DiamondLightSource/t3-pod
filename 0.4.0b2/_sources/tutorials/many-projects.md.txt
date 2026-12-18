# Work on several projects at once

T3 is built to manage many projects. Run one t3-pod on a folder that holds them
all, such as `/scratch/$USER/code`:

```bash
cd /scratch/$USER/code
t3-pod
```

The folder appears in the container as `/workspaces/code`. Agents can change
everything in it, so keep only projects you trust there.

## A project per repository

For each repository you're working on, press **Ctrl+K**, type `add project`
and choose **Add project**. Choose **Local folder** and enter its path, such as
`/workspaces/code/dodal`. T3 opens a new thread in it, ready for your first
prompt.

Threads can talk to each other. For example, in the dodal thread:

> Ask the thread in blueapi to check that its tests pass with this change.

## Python projects

The container has uv. In each project, from its top folder:

```bash
uv sync
uv run tox -e tests
```

Its environment goes in `.venv-pod`, so your host's `.venv` is left alone. Each
project gets its own.

## Tips

- One thread per task. Start a new one rather than changing topic.
- For parallel work in one repository, start threads in a new worktree, so
  their changes don't collide. Worktree files live in the container, but their
  branches and commits are in the host repository.
- Ask an agent to have another one review its work before you merge.

More on the [Python tools](python-projects).
