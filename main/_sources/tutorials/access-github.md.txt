# Give agents GitHub and GitLab access

You keep GitHub tokens in your host keyring. Agents use them through t3-pod,
but never see them. Run these on the host.

## Read

Create a fine-grained token with public read-only access, then save it as
`readonly`:

```bash
t3-pod gh-auth --add readonly
```

Paste the token at the prompt, and press Enter at the sharing question to keep
it on the host. From the next launch, t3-pod grants `readonly` automatically:
agents can read GitHub. To use it in a
session that's already running:

```bash
cd your_project_folder
t3-pod gh-auth --grant readonly
```

## Write

To let agents push and open pull requests, create a second fine-grained token,
limited to the repositories you need, with write access to **Contents** and
**Pull requests**. Name it after what it can do, such as `dodal-write` for one
limited to dodal. Then you can tell from the name which token to grant to which
project. Save it and grant it to the running session:

```bash
t3-pod gh-auth --add dodal-write
cd your_project_folder
t3-pod gh-auth --grant dodal-write
```

t3-pod remembers `dodal-write` for this project, and asks before granting it
again at the next launch.

See what's granted, and take write access away, which also forgets it for this
project:

```bash
t3-pod gh-auth --list
t3-pod gh-auth --remove dodal-write
```

## GitLab

The same commands work with `glab-auth`. For a GitLab inside your network, add
the host and `--internal`:

```bash
t3-pod glab-auth --host git.example.org --add ioc-repos-write
cd your_project_folder
t3-pod glab-auth --host git.example.org --grant ioc-repos-write --internal
```

Details: [GitHub access](../how-to/github-access.md) and
[GitLab access](../how-to/gitlab-access.md).
