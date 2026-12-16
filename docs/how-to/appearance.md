# Share appearance defaults

Create `~/.config/t3-pod/appearance.toml` on the host. Close and reopen
the t3-pod window to pick up changes. For example, give every fresh folder
the same interface size and make one folder stand out:

```toml
[defaults]
fontSizeInterface = 18
fontSizeCode = 15
appearance = "system"
theme = "ocean"

[projects."/home/me/code/controls"]
theme = "ember"
```

Use the absolute project directory from `pwd -P`. Each project entry pins
only the listed settings. Remove a pin to follow its configured default
again. Removing a default leaves the last value in the browser.

## Override and reset

You can also choose a different theme or size in T3's settings. A value
that differs from the last inherited value on reopening stays local,
even across container recreation. A file pin takes priority over UI edits.
Pin a value in the file if you want to keep it even though it currently
matches the default.

T3 saves all font settings during onboarding. On first use of each font
default, t3-pod treats the factory value as untouched. These values are
16 for interface, 14 for prompt, 13 for code, 12 for terminal and an empty
terminal family. A previous intentional choice of the same value is
indistinguishable. Pin it with e.g. `fontSizeCode = 13` in the project
table. Other existing values stay local, including later UI edits that
return an inherited size to its factory value.

To adopt a default in an existing folder or reset a UI edit, put `"inherit"` against that field and open
the window once:

```toml
[projects."/home/me/code/controls"]
theme = "inherit"
```

Then remove that line. The reset runs once and leaves other fields alone.
Resetting the theme also clears any light/dark theme mix. The appearance
mode has its own setting.

## Supported fields in T3 0.1.16

| Field | Values |
| --- | --- |
| `theme` | `t3-chat`, `grove`, `ocean`, `ember`, `iris` or a custom table |
| `appearance` | `system`, `light`, `dark` |
| `fontSizeInterface`, `fontSizePrompt` | Integers 12–20 |
| `fontSizeCode` (editor) | Integer 10–18 |
| `fontSizeTerminal` | Integer 8–20 |
| `fontFamilyTerminal` | One installed font family, e.g. `"Fira Code"` |
| `chatWidth` | `comfortable`, `wide`, `full` |
| `htmlPreviewWidth` | `chat`, `wide`, `full` |
| `diffLayout` | `stacked`, `split` |
| `diffColorScheme` | `red-green`, `blue-orange` |

Terminal colours belong to the theme. Replace the `theme` line with a
table like this, or use `[projects."/home/me/code/controls".theme]`:

```toml
[defaults.theme]
name = "Harbour"
appearance = "dark"
colors = { canvas = "#112233", accent = "#80ccff", terminalBackground = "#001122" }
variants.light = { canvas = "#ffffff", terminalForeground = "#112233" }
```

The opposite variant is optional. A single palette always uses its own
mode. Use `#RRGGBB` for `canvas`, `chrome`, `surface`, `text`, `accent`,
`sidebar`, `sidebarForeground`, `terminalBackground`, `terminalForeground`,
`terminalCursor`, `terminalSelection`, `terminalScrollbar` or
`terminalScrollbarHover`. T3 fills omitted colours. Changing the palette
adds a new saved theme and keeps previous versions. Theme names (up to 48
characters) and font families (up to 200) start with an ASCII letter or
digit and can also contain spaces, underscores and hyphens.

These settings apply to t3-pod windows for dedicated, devcontainer and
`--isolated` launches. The launcher sends only validated appearance values
to the project's private browser. It shares no browser data or window,
tab or panel state. With no file, it makes no changes. CSS, arbitrary
theme JSON and font installation are unsupported. The separate `t3 theme
set` command publishes an environment choice that can supersede a browser
selection. Use `t3 theme show` to inspect it.
