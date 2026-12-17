"""Seed only simple, portable preferences in this project's T3 0.1.16 web client."""

import hashlib
import json
import re
import tomllib
from pathlib import Path
from typing import Any, cast

from . import settings

# Low, high and T3's factory value.
NUMBERS = {
    "fontSizeInterface": (12, 20, 16),
    "fontSizePrompt": (12, 20, 14),
    "fontSizeCode": (10, 18, 13),
    "fontSizeTerminal": (8, 20, 12),
    "appearanceContrast": (50, 200, 100),
    "glassOpacity": (40, 100, 80),
    "panelAnimationDurationMs": (0, 400, 0),
}
# T3's factory value comes first, except for theme and appearance.
CHOICES = {
    "theme": ("t3-chat", "grove", "ocean", "ember", "iris"),
    "appearance": ("system", "light", "dark"),
    "chatWidth": ("comfortable", "wide", "full"),
    "htmlPreviewWidth": ("chat", "wide", "full"),
    "diffLayout": ("stacked", "split"),
    "diffColorScheme": ("red-green", "blue-orange"),
    "sidebarProjectGroupingMode": ("repository", "repository_path", "separate"),
    "sidebarProjectSortOrder": ("updated_at", "created_at", "manual"),
    "sidebarThreadSortOrder": ("updated_at", "created_at"),
    "sideThreadOpenTarget": ("panel", "main"),
    "sendShortcut": ("enter", "mod-enter-multiline", "mod-enter"),
    "followUpBehavior": ("steer", "queue"),
    "toolCallVisibility": ("showAll", "hideSuccessful", "hideAll", "zen"),
    "effortDisplay": ("label", "bars"),
    "timestampFormat": ("locale", "12-hour", "24-hour"),
    "notificationMode": ("off", "notifications", "sound", "notifications-and-sound"),
    "screenReaderAnnouncements": ("status", "messages", "everything"),
}
# T3's factory value.
TOGGLES = {
    "sidebarWorkingShelfEnabled": True,
    "boringSidebarEnabled": False,
    "boringSidebarMultilineRows": False,
    "threadDetailsUsageEnabled": False,
    "composerRichTextEnabled": True,
    "persistComposerContextStrip": False,
    "showSkillsInSlashMenu": True,
    "proactivePanelsEnabled": False,
    "usageLimitsShowUsed": False,
    "mathRenderingEnabled": False,
    "diffFilesCollapsed": True,
    "diffIgnoreWhitespace": True,
    "wordWrap": True,
    "pullRequestLinksOpenInApp": True,
    "confirmThreadArchive": False,
    "confirmTerminalClose": True,
    "confirmThreadDelete": True,
    "confirmThreadUnpin": False,
    "inAppNotificationsEnabled": False,
    "screenReaderWindowTitle": False,
}
# T3 0.1.16 writes all these values when onboarding saves client settings.
# It stores theme and appearance elsewhere.
FACTORY: dict[str, Any] = {
    "fontFamilyTerminal": "",
    **{key: factory for key, (_, _, factory) in NUMBERS.items()},
    **{k: v[0] for k, v in CHOICES.items() if k not in ("theme", "appearance")},
    **TOGGLES,
}
COLORS = {
    "canvas",
    "chrome",
    "surface",
    "text",
    "accent",
    "sidebar",
    "sidebarForeground",
    "terminalBackground",
    "terminalForeground",
    "terminalCursor",
    "terminalSelection",
    "terminalScrollbar",
    "terminalScrollbarHover",
}


def table(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("expected a table")
    return cast(dict[str, Any], value)


def palette(value: object) -> None:
    colors = table(value)
    if (
        not colors
        or colors.keys() - COLORS
        or not all(
            isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)
            for v in colors.values()
        )
    ):
        raise ValueError("expected supported theme roles with #RRGGBB colours")


def custom_theme(value: object) -> dict[str, Any]:
    theme = table(value).copy()
    name = theme.pop("name", None)
    if (
        theme.keys() - {"appearance", "colors", "variants"}
        or not isinstance(name, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,47}", name)
        or theme.get("appearance") not in ("light", "dark")
    ):
        raise ValueError(
            "expected theme name, appearance, colors and optional variants"
        )
    palette(theme.get("colors"))
    for mode, colors in table(theme.get("variants", {})).items():
        if mode not in ("light", "dark") or mode == theme["appearance"]:
            raise ValueError("expected a variant for the opposite appearance")
        palette(colors)
    # A changed palette gets a new id. Never replace a user's saved theme.
    digest = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    return dict(theme, label=name, id="pod-" + digest[:20])


def validate(values: dict[str, Any], project: bool = False) -> None:
    for key, value in values.items():
        if key not in FACTORY and key not in CHOICES:
            raise ValueError(f"unknown setting {key!r}")
        if value == "inherit":
            if not project:
                raise ValueError(f"{key}: inherit is only valid for project settings")
            continue
        if key == "theme" and isinstance(value, dict):
            values[key] = custom_theme(cast(dict[str, Any], value))
        elif key in NUMBERS:
            low, high, _ = NUMBERS[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{key} must be an integer from {low} to {high}")
        elif key in CHOICES:
            if value not in CHOICES[key]:
                raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
        elif key in TOGGLES:
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false")
        elif not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9 _-]{0,199}", value
        ):
            raise ValueError(f"{key} must be a font family name")


def script(project: Path) -> str:
    path = settings.config_path().with_name("appearance.toml")
    if not path.exists():
        return ""
    try:
        config = tomllib.loads(path.read_text())
        if config.keys() - {"defaults", "projects"}:
            raise ValueError("expected [defaults] and [projects] tables")
        defaults = table(config.get("defaults", {}))
        validate(defaults)
        projects = table(config.get("projects", {}))
        for folder, values in projects.items():
            if not Path(folder).is_absolute():
                raise ValueError("use absolute project paths")
            validate(table(values), project=True)
        own = projects.get(str(project), {})
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if not defaults and not own:
        return ""
    args = json.dumps([FACTORY, defaults, own], sort_keys=True)
    return APPLY + f"(...{args});"


# Runs before T3 reads localStorage, in an isolated world without host bindings.
# Keep provenance beside the client data. Nothing is read back over the pipe.
APPLY = """
((factory, defaults, own) => {
  if (window !== top || location.origin !== "http://127.0.0.1:3773") return;
  if (location.search?.startsWith("?t3-pod-launch="))
    history.replaceState(history.state, "", location.pathname + location.hash);
  const storage = window.localStorage;
  const record = "t3-pod:appearance:v1";
  const settings = "t3code:client-settings:v1";
  const theme = "t3code:theme";
  const halves = "t3code:theme-halves:v1";
  const mode = "t3code:theme-appearance-mode";
  const saved = "t3code:themes:v1";
  const read = key => JSON.parse(storage.getItem(key) ?? "{}");
  const state = read(record), client = read(settings);
  const object = x => x && typeof x === "object" && !Array.isArray(x);
  if (!object(state) || !object(client)) return;
  const oldTheme = storage.getItem(theme);
  const follow = storage.getItem("t3code:theme-follow-system");
  const legacyMode = ["true", "false"].includes(follow) ||
    ["light", "dark", "t3-chat-dark"].includes(oldTheme);
  function library(key) {
    try {
      const entries = JSON.parse(storage.getItem(key) ?? "[]");
      return Array.isArray(entries) ? entries : null;
    } catch { return null; }
  }
  // T3 derives the mode from the selected theme until it has an explicit mode.
  function preserveMode() {
    if (storage.getItem(mode) !== null) return;
    const find = key => library(key)?.find(t => t?.id === oldTheme);
    const custom = find(saved) ?? find("t3code:environment-themes:v1");
    const system = !oldTheme || oldTheme === "system";
    const dark = ["dark", "t3-chat-dark"].includes(oldTheme) ||
      custom?.appearance === "dark";
    const effective = follow === "true" || (follow !== "false" && system)
      ? "system" : dark ? "dark" : "light";
    storage.setItem(mode, effective);
    // A mode generated for a fresh profile can still inherit a later default.
    if (!legacyMode) state.appearance ??= {last:effective};
  }
  let dirty = false;
  for (const [key, choice] of Object.entries({...defaults, ...own})) {
    const reset = own[key] === "inherit";
    const value = reset ? defaults[key] : choice;
    if (value === undefined) continue;
    const pin = Object.hasOwn(own, key) && !reset;
    const previous = state[key];
    const current = key === "theme" ? storage.getItem(theme)
      : key === "appearance" ? storage.getItem(mode) : client[key];
    const themes = key === "theme" && (object(value) || previous?.palette)
      ? library(saved) : [];
    if (!themes) continue;
    const byId = new Map(themes.map(t => [t?.id, t]));
    const edited = previous?.palette &&
      JSON.stringify(byId.get(current)) !== previous.palette;
    const mixed = key === "theme" && storage.getItem(halves) !== null;
    const legacy = key === "appearance" && legacyMode;
    // A UI edit stays local even if the default later happens to match it.
    const local = mixed || edited || (previous
      ? previous.local || current !== previous.last
      : (current != null && current !== factory[key]) || legacy);
    if (!pin && !(reset && !previous?.reset) && local) {
      state[key] = {local:true, reset};
      continue;
    }
    let last = value, palette;
    if (key === "theme") {
      if (object(value)) {
        // A reset after an in-place edit keeps the edited copy in the library.
        last = value.id;
        let suffix = 0;
        while (byId.has(last) &&
               JSON.stringify(byId.get(last)) !== JSON.stringify({...value, id:last}))
          last = value.id + "-" + ++suffix;
        const entry = {...value, id:last};
        if (!byId.has(last))
          storage.setItem(saved, JSON.stringify([...themes, entry]));
        palette = JSON.stringify(entry);
      }
      preserveMode();
      storage.removeItem(halves);
      storage.setItem(theme, last);
    } else if (key === "appearance") {
      storage.setItem(mode, value);
    } else if (current !== value) {
      client[key] = value;
      dirty = true;
    }
    state[key] = {last, palette, reset};
  }
  if (dirty) storage.setItem(settings, JSON.stringify(client));
  storage.setItem(record, JSON.stringify(state));
})
"""
