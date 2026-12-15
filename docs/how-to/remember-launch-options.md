# Remember launch options

t3-pod remembers each project's launch options, so a plain `t3-pod` or
`t3-pod shell` launches it the same way again and reuses its kept container.

## Per project

The launch options are `--allow`, `--allow-ip`, `--forward`, `--mount`, `--mount-rw`,
`--devcontainer`/`--dedicated`, `--strict`, `--writable-parent`,
`--isolated`, `--config-profile`, `--env-file`, `--no-env-file` and
`--no-gh-auth`. Your answer to the devcontainer question is remembered too;
a project without a devcontainer is asked once it has one.

- A launch **without** any launch option uses the saved ones, and says so
  in the launch summary.
- A launch **with** any launch option uses only the options given, and they
  replace all the saved ones; the summary says so. To change one option,
  give the full set again.
- `t3-pod reset` forgets them, along with the kept container.

`--project` and `--yes` are not launch options. The saved options live in
`~/.local/share/t3-pod/<key>/options.json`, out of the agent's reach.

```bash
t3-pod --mount ~/data --allow pypi.org files.pythonhosted.org
t3-pod            # the same mounts and hosts, the same container
t3-pod --strict   # only --strict now: no mount, and no HTTPS host list
                  # (public hosts, or only those in config.toml)
```

## Host-wide defaults

`~/.config/t3-pod/config.toml` adds options to every launch of every
project. It takes lists for `allow`, `allow-ip`, `mount`, `mount-rw` and
`gh-auth` (GitHub profiles to grant, as `t3-pod gh-auth --grant NAME` would):

```toml
allow = ["github.com", "api.github.com", "pypi.org", "files.pythonhosted.org"]
allow-ip = ["pmac-01:22,23"]
mount = ["~/reference-data"]
```

They are added to the project's own options, which are saved without
them, so a change to the file applies to every project. `allow` there
restricts projects that otherwise allow all public hosts. Use absolute or
`~` paths.

## Confirmation

The launch summary lists everything. The question `Start with agent write
access? [y/N]` is asked only when what the agent can reach differs from the
last launch you approved for this project: the allowed HTTPS hosts, TCP
grants, pod forwards, mounts, `--strict`, the provider profile, the environment file and
the choice of workspace. `--yes` approves without asking. A devcontainer's
host commands are approved separately, as before.

## Keep live grants

[GitHub grants](github-access.md) update the project's remembered profile
names immediately. Each new interactive session asks about additional
profiles after automatic `readonly` access. Replacing launch options preserves the names.
`t3-pod reset` forgets them.

Live HTTPS and TCP changes in a desktop session last until it stops.
Use `--allow`, `--allow-ip` and `--forward` at launch for persistent rules. For an
interactive foreground launch, t3-pod offers to save changed network rules
when the owning command exits normally. Accepting saves and approves them
without copying host-wide defaults.
