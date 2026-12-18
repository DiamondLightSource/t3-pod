# Several projects in one pod

One t3-pod on a folder of repositories serves them all, with a T3 project
for each.

![The host folder /scratch/$USER/code appears in the container as /workspaces/code, with the same files. Each repository has its host .venv and, beside it, a .venv-pod used in the pod. T3 has a project with threads for each repository, and threads can message each other. T3's state and worktrees live in the container's /root/.t3 volume.](../_static/diagrams/many-projects.svg)

- Agents can change everything in the folder, so keep only trusted projects
  there.
- Worktree files stay in the volume. Their branches and commits are in the
  host repository.
- Walkthrough: [](../tutorials/many-projects.md); Python tools:
  [](../how-to/terminal.md).
