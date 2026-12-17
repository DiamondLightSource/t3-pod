# Share appearance and other T3 settings

Each folder has its own T3 settings. To share defaults between them,
create `~/.config/t3-pod/appearance.toml` on the host. Close and reopen
the t3-pod window to pick up changes. For example, give every fresh folder
the same interface size, keep running threads in the main sidebar list
and make one folder stand out:

```toml
[defaults]
fontSizeInterface = 18
fontSizeCode = 15
appearance = "system"
theme = "ocean"
sidebarWorkingShelfEnabled = false

[projects."/home/me/code/controls"]
theme = "ember"
```

Use the absolute project directory from `pwd -P`. Each project entry pins
only the listed settings. Remove a pin to follow its configured default
again. Removing a default leaves the last value in the browser.

## Override and reset

You can also choose a different value in T3's settings. A value
that differs from the last inherited value on reopening stays local,
even across container recreation. A file pin takes priority over UI edits.
Pin a value in the file if you want to keep it even though it currently
matches the default.

T3 saves all fields except `theme` and `appearance` during onboarding. When
you first set a default for one of these fields, t3-pod treats its factory
value as untouched. If you chose that value deliberately, pin it in the project
table (for example, `fontSizeCode = 13`). Other existing values stay local,
as do later UI edits that return an inherited setting to its factory value.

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

The factory value is first or in brackets. Write choices in quotes, and
`true`, `false` and numbers without.

| Field | Values |
| --- | --- |
| **Appearance** | |
| `theme` | `t3-chat`, `grove`, `ocean`, `ember`, `iris` or a custom table |
| `appearance` | `system`, `light`, `dark` |
| `fontSizeInterface`, `fontSizePrompt` | Integers 12–20 (16 and 14) |
| `fontSizeCode` (editor) | Integer 10–18 (13) |
| `fontSizeTerminal` | Integer 8–20 (12) |
| `fontFamilyTerminal` | One installed font family, e.g. `"Fira Code"` (unset, T3's own font) |
| `chatWidth` | `comfortable`, `wide`, `full` |
| `htmlPreviewWidth` | `chat`, `wide`, `full` |
| `appearanceContrast` (percent) | Integer 50–200 (100) |
| `glassOpacity` (percent) | Integer 40–100 (80) |
| `panelAnimationDurationMs` | Integer 0–400 (0, off) |
| **Sidebar and threads** | |
| `sidebarWorkingShelfEnabled` (Working section) | `true`, `false` |
| `sidebarProjectGroupingMode` | `repository`, `repository_path`, `separate` |
| `sidebarProjectSortOrder` | `updated_at`, `created_at`, `manual` |
| `sidebarThreadSortOrder` | `updated_at`, `created_at` |
| `boringSidebarEnabled` (group by project) | `false`, `true` |
| `boringSidebarMultilineRows` (two-line folder rows) | `false`, `true` |
| `sideThreadOpenTarget` (subagents and side chats) | `panel`, `main` |
| `threadDetailsUsageEnabled` | `false`, `true` |
| **Chat and composer** | |
| `sendShortcut` | `enter`, `mod-enter-multiline`, `mod-enter` |
| `followUpBehavior` | `steer`, `queue` |
| `composerRichTextEnabled` | `true`, `false` |
| `persistComposerContextStrip` (branch controls) | `false`, `true` |
| `showSkillsInSlashMenu` | `true`, `false` |
| `proactivePanelsEnabled` | `false`, `true` |
| `toolCallVisibility` | `showAll`, `hideSuccessful`, `hideAll`, `zen` |
| `effortDisplay` | `label`, `bars` |
| `usageLimitsShowUsed` | `false`, `true` |
| `mathRenderingEnabled` | `false`, `true` |
| `timestampFormat` | `locale`, `12-hour`, `24-hour` |
| **Diffs, files and pull requests** | |
| `diffLayout` | `stacked`, `split` |
| `diffColorScheme` | `red-green`, `blue-orange` |
| `diffFilesCollapsed`, `diffIgnoreWhitespace`, `wordWrap` | `true`, `false` |
| `pullRequestLinksOpenInApp` | `true`, `false` |
| **Confirmations and notifications** | |
| `confirmTerminalClose`, `confirmThreadDelete` | `true`, `false` |
| `confirmThreadArchive`, `confirmThreadUnpin` | `false`, `true` |
| `notificationMode` | `off`, `notifications`, `sound`, `notifications-and-sound` |
| `inAppNotificationsEnabled` | `false`, `true` |
| **Screen readers** | |
| `screenReaderAnnouncements` | `status`, `messages`, `everything` |
| `screenReaderWindowTitle` | `false`, `true` |

Desktop notifications also need the browser's permission in each folder.
If they don't appear, turn **Thread notifications** off and on again in that
window's settings. T3's desktop-only and macOS-only settings are unsupported.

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
`--isolated` launches. The launcher sends only validated values
to the project's private browser. It shares no browser data or window,
tab or panel state. With no file, it makes no changes. CSS, arbitrary
theme JSON and font installation are unsupported. The separate `t3 theme
set` command publishes an environment choice that can supersede a browser
selection. Use `t3 theme show` to inspect it.
