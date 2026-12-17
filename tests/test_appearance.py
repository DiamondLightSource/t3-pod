"""Run the bootstrap in Node with separate mock localStorage objects."""

import json
import subprocess
import threading
from pathlib import Path

import pytest

from t3_pod import appearance, devcontainer, links


def launch(
    path: Path,
    config: str | None,
    profile: dict[str, str],
    folder: str = "/one",
    origin: str = "http://127.0.0.1:3773",
) -> dict[str, str]:
    if config is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(config)
    script = appearance.script(Path(folder))
    assert "/one" not in script and "/two" not in script
    fixture = f"""
    const data = {json.dumps(profile)};
    const location = {{origin:{json.dumps(origin)}}};
    const window = {{localStorage: {{
      getItem: k => data[k] ?? null,
      setItem: (k, v) => data[k] = String(v),
      removeItem: k => delete data[k],
    }}}}, top = window;
    {script}
    console.log(JSON.stringify(data));
    """
    return json.loads(subprocess.check_output([devcontainer.node(), "-e", fixture]))


CLIENT = "t3code:client-settings:v1"
THEME = "t3code:theme"
MODE = "t3code:theme-appearance-mode"
SAVED = "t3code:themes:v1"
DEFAULTS = """[defaults]
theme = "grove"
appearance = "system"
fontSizeInterface = 17
fontSizeCode = 15
"""


def test_projects_and_ui_edits(tmp_path: Path):
    path = tmp_path / "appearance.toml"
    assert appearance.script(Path("/one")) == ""
    config = DEFAULTS + '[projects."/two"]\nfontFamilyTerminal = "Second"'
    assert "Second" not in launch_script(path, config)
    a = launch(path, config, {"pair": "private", CLIENT: '{"favorites":["local"]}'})
    b = launch(path, config, {}, "/two")
    assert a[THEME] == b[THEME] == "grove"
    assert json.loads(a[CLIENT])["fontSizeInterface"] == 17
    assert json.loads(b[CLIENT]) == {
        "fontSizeInterface": 17,
        "fontSizeCode": 15,
        "fontFamilyTerminal": "Second",
    }
    # T3 edits in one window survive reopening with a replacement container.
    a[THEME] = "iris"
    a[CLIENT] = json.dumps({**json.loads(a[CLIENT]), "fontSizeCode": 12})
    a = launch(path, config, a)
    assert a[THEME] == "iris"
    config = config.replace("17", "19").replace("grove", "ocean").replace("15", "14")
    a = launch(path, config, a)
    b = launch(path, config, b, "/two")
    assert a[THEME] == "iris" and b[THEME] == "ocean"
    assert json.loads(a[CLIENT]) == {
        "fontSizeInterface": 19,
        "fontSizeCode": 12,
        "favorites": ["local"],
    }
    assert json.loads(b[CLIENT])["fontSizeInterface"] == 19
    assert a["pair"] == "private" and "pair" not in b
    config += '\n[projects."/one"]\ntheme = "inherit"'
    a = launch(path, config, a)
    assert a[THEME] == "ocean"
    assert json.loads(a[CLIENT])["fontSizeCode"] == 12
    a = launch(path, DEFAULTS, a)
    assert a[THEME] == "grove"
    assert json.loads(a[CLIENT])["fontSizeCode"] == 12


def launch_script(path: Path, config: str) -> str:
    path.write_text(config)
    return appearance.script(Path("/one"))


def test_defaults_added_after_onboarding(tmp_path: Path):
    path = tmp_path / "appearance.toml"
    a = launch(path, '[defaults]\ntheme = "ocean"', {})
    # Onboarding writes a full client settings record even for untouched settings.
    a[CLIENT] = json.dumps(
        {
            "fontSizeInterface": 16,
            "fontSizePrompt": 14,
            "fontSizeCode": 13,
            "fontSizeTerminal": 12,
            "fontFamilyTerminal": "",
            "chatWidth": "comfortable",
            "htmlPreviewWidth": "chat",
            "diffLayout": "stacked",
            "diffColorScheme": "red-green",
            "onboardingCompletedAt": "done",
        }
    )
    config = (
        DEFAULTS
        + 'fontSizePrompt = 18\nfontSizeTerminal = 16\nfontFamilyTerminal = "Mono"'
        '\nchatWidth = "wide"\nhtmlPreviewWidth = "full"'
        '\ndiffLayout = "split"\ndiffColorScheme = "blue-orange"'
    )
    b = launch(path, config + '\n[projects."/one"]\nfontSizeCode = 13', a)
    assert json.loads(b[CLIENT])["fontSizeCode"] == 13
    a = launch(path, config, a)
    assert json.loads(a[CLIENT]) == {
        "fontSizeInterface": 17,
        "fontSizePrompt": 18,
        "fontSizeCode": 15,
        "fontSizeTerminal": 16,
        "fontFamilyTerminal": "Mono",
        "chatWidth": "wide",
        "htmlPreviewWidth": "full",
        "diffLayout": "split",
        "diffColorScheme": "blue-orange",
        "onboardingCompletedAt": "done",
    }
    # Returning a tracked value to its factory setting is a local edit.
    a[CLIENT] = json.dumps(
        {**json.loads(a[CLIENT]), "fontSizeCode": 13, "diffLayout": "stacked"}
    )
    a = launch(path, config.replace("15", "16"), a)
    assert json.loads(a[CLIENT])["fontSizeCode"] == 13
    assert json.loads(a[CLIENT])["diffLayout"] == "stacked"


@pytest.mark.parametrize(
    "key, factory, default, other",
    [
        ("sidebarWorkingShelfEnabled", True, False, True),
        ("confirmThreadArchive", False, True, False),
        ("timestampFormat", "locale", "24-hour", "12-hour"),
        ("panelAnimationDurationMs", 0, 200, 400),
    ],
)
def test_each_kind_of_field(
    tmp_path: Path, key: str, factory: object, default: object, other: object
):
    path = tmp_path / "appearance.toml"
    config = f"[defaults]\n{key} = {json.dumps(default)}\n"

    def value(config: str, profile: dict[str, str]) -> object:
        profile.update(launch(path, config, profile))
        return json.loads(profile[CLIENT])[key]

    assert value(config, {}) == default
    assert value(config, {CLIENT: json.dumps({key: factory})}) == default
    # A later UI edit stays local until the folder pins or resets the field.
    profile: dict[str, str] = {}
    value(config, profile)
    profile[CLIENT] = json.dumps({key: other})
    assert value(config, profile) == other
    project = config + f'[projects."/one"]\n{key} = '
    assert value(project + '"inherit"', profile) == default
    assert value(project + json.dumps(other), profile) == other


def test_upgrade_pins_and_independent_reset(tmp_path: Path):
    path = tmp_path / "appearance.toml"
    halves = "t3code:theme-halves:v1"
    existing = {
        THEME: "ember",
        MODE: "light",
        halves: '{"dark":"iris"}',
        CLIENT: '{"fontSizeCode":11}',
    }
    a = launch(path, DEFAULTS, existing)
    assert a[THEME] == "ember" and a[MODE] == "light" and a[halves] == existing[halves]
    assert json.loads(a[CLIENT])["fontSizeCode"] == 11
    config = DEFAULTS + '[projects."/one"]\ntheme = "grove"\nfontSizeCode = 16'
    a = launch(path, config, a)
    assert a[THEME] == "grove" and halves not in a
    a = launch(path, config.replace('theme = "grove"', 'theme = "iris"', 1), a)
    assert a[THEME] == "grove"
    a = launch(path, DEFAULTS.replace("grove", "ocean"), a)
    assert a[THEME] == "ocean" and a[MODE] == "light"
    assert json.loads(a[CLIENT])["fontSizeCode"] == 15
    assert launch(path, DEFAULTS, existing, origin="https://example.org") == existing


@pytest.mark.parametrize(
    "profile, expected",
    [
        ({}, "system"),
        ({THEME: "system"}, "system"),
        ({THEME: "light"}, "light"),
        ({THEME: "dark"}, "dark"),
        ({THEME: "t3-chat-dark"}, "dark"),
        ({THEME: "dark", "t3code:theme-follow-system": "true"}, "system"),
        ({"t3code:theme-follow-system": "false"}, "light"),
        (
            {
                THEME: "mine",
                SAVED: '[{"id":"mine","label":"Mine","appearance":"dark","colors":{}}]',
            },
            "dark",
        ),
    ],
)
def test_theme_preserves_mode(tmp_path: Path, profile: dict[str, str], expected: str):
    path = tmp_path / "appearance.toml"
    config = '[defaults]\ntheme = "ocean"'
    if profile:
        config += '\n[projects."/one"]\ntheme = "inherit"'
    a = launch(path, config, profile)
    assert a[THEME] == "ocean" and a[MODE] == expected
    if not profile:
        a = launch(path, config + '\nappearance = "dark"', a)
        assert a[MODE] == "dark"


@pytest.mark.parametrize("removed", [None, "", "[defaults]\nchatWidth = 'wide'"])
def test_unpinned_ui_edits_before_defaults(tmp_path: Path, removed: str | None):
    path = tmp_path / "appearance.toml"
    pins = '[projects."/one"]\ntheme = "ember"\nfontSizeCode = 16'
    a = launch(path, pins, {})
    assert a[THEME] == "ember" and a[MODE] == "system"
    assert json.loads(a[CLIENT])["fontSizeCode"] == 16
    a = launch(path, removed, a)
    a[THEME] = "iris"
    a[CLIENT] = json.dumps({**json.loads(a[CLIENT]), "fontSizeCode": 11})
    a = launch(path, removed, a)
    a = launch(path, '[defaults]\ntheme = "ocean"\nfontSizeCode = 15', a)
    assert a[THEME] == "iris" and json.loads(a[CLIENT])["fontSizeCode"] == 11


def test_corrupt_theme_library(tmp_path: Path):
    config = """[defaults]
fontSizeCode = 15
theme = {name="Sea", appearance="dark", colors={canvas="#112233"}}
"""
    a = launch(tmp_path / "appearance.toml", config, {SAVED: "{"})
    assert a[SAVED] == "{" and THEME not in a
    assert json.loads(a[CLIENT])["fontSizeCode"] == 15


def test_custom_theme(tmp_path: Path):
    path = tmp_path / "appearance.toml"
    config = """[defaults]
appearance = "dark"
diffLayout = "split"
fontSizeTerminal = 18
[defaults.theme]
name = "Sea"
appearance = "dark"
colors = {canvas="#112233", terminalBackground="#123456"}
variants.light = {terminalCursor="#abcdef"}
"""
    a = launch(path, config, {SAVED: '[{"id":"mine"}]'})
    assert a == launch(path, config, a)
    mine, theme = json.loads(a[SAVED])
    assert mine == {"id": "mine"}
    assert theme["id"] == a[THEME] and theme["label"] == "Sea"
    assert theme["colors"]["terminalBackground"] == "#123456"
    assert theme["variants"]["light"]["terminalCursor"] == "#abcdef"
    b = launch(path, config.replace("123456", "ffffff"), a)
    assert b[THEME] != a[THEME]
    assert json.loads(b[SAVED])[:2] == [mine, theme]
    theme["colors"]["canvas"] = "#000000"
    a[SAVED] = json.dumps([mine, theme])
    a = launch(path, DEFAULTS, a)
    assert a[THEME] == theme["id"]
    a = launch(path, config + '\n[projects."/one"]\ntheme = "inherit"', a)
    assert a[THEME] != theme["id"]
    assert json.loads(a[SAVED])[1] == theme
    assert json.loads(a[SAVED])[2]["colors"]["canvas"] == "#112233"


@pytest.mark.parametrize(
    "bad",
    [
        'provider = "secret"',
        'theme = "unknown"',
        "fontSizeInterface = true",
        "fontSizeTerminal = 21",
        "fontSizeCode = 9",
        'appearance = "inherit"',
        'fontFamilyTerminal = "inherit"',
        'fontFamilyTerminal = "/private/file"',
        'chatWidth = "huge"',
        'theme = {name="X", appearance="light", colors={canvas="url(x)"}}',
        'theme = {name="X", appearance="light", colors={token="#abcdef"}}',
        'theme = {name="X", appearance="light", colors={text="#ababab"}, css="x"}',
    ],
)
def test_reject_non_cosmetic_or_invalid_config(tmp_path: Path, bad: str):
    with pytest.raises(ValueError, match="appearance.toml"):
        launch_script(tmp_path / "appearance.toml", "[defaults]\n" + bad)


@pytest.mark.parametrize(
    "key, bad",
    [
        ("wordWrap", "1"),
        ("wordWrap", '"true"'),
        ("wordWrap", '"inherit"'),
        ("timestampFormat", '"24h"'),
        ("timestampFormat", "true"),
        ("glassOpacity", "39"),
        ("glassOpacity", "80.0"),
        ("confirmQuit", '"hold"'),
    ],
)
def test_error_names_field(tmp_path: Path, key: str, bad: str):
    with pytest.raises(ValueError, match=f"appearance.toml: .*{key}"):
        launch_script(tmp_path / "appearance.toml", f"[defaults]\n{key} = {bad}")


def test_private_pipe_without_opener(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PATH", "")
    command = ["chrome"]
    assert links.configure(command, "seed()")
    assert "--remote-debugging-pipe" in command
    sent: list[links.Message] = []
    installed = threading.Event()
    pipe = links.Links(sent.append, None, "seed()", installed)
    # The app has started loading before the private pipe attached.
    params = {"sessionId": "page", "waitingForDebugger": False}
    pipe.handle({"method": "Target.attachedToTarget", "params": params})
    assert [msg["method"] for msg in sent] == [
        "Page.enable",
        "Page.addScriptToEvaluateOnNewDocument",
        "Runtime.runIfWaitingForDebugger",
    ]
    assert sent[1]["params"] == {
        "source": "seed()",
        "worldName": "t3-pod-appearance",
        "runImmediately": True,
    }
    pipe.handle({"id": sent[0]["id"], "result": {}})
    assert not installed.is_set()
    pipe.handle({"id": sent[1]["id"], "result": {"identifier": "1"}})
    assert installed.is_set()
