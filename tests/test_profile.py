import os
import stat
import tomllib
from pathlib import Path

import pytest

from personal_agent import profile

ROOT = Path(__file__).resolve().parents[1]


def test_example_profile_is_the_packaged_one_and_matches_the_defaults():
    packaged = profile.example_text()
    assert (ROOT / "examples" / "profile.toml").read_text() == packaged
    raw = tomllib.loads(packaged)
    for section, values in profile.DEFAULTS.items():
        assert raw[section] == values, section


def test_missing_profile_names_the_fix(tmp_path):
    with pytest.raises(profile.ProfileError, match="pa init"):
        profile.load(tmp_path / "profile.toml")


def test_default_path_follows_pa_config_dir():
    assert profile.default_path() == Path(os.environ["PA_CONFIG_DIR"]) / "profile.toml"


def test_partial_profile_is_merged_over_defaults_and_expanded(tmp_path):
    path = tmp_path / "profile.toml"
    path.write_text('[agent]\nlanguage = "Japanese"\n[workspace]\ninbox = "~/pa/inbox"\n'
                    '[modules]\nsweep = true\n[custom]\nkept = 1\n')
    prof = profile.load(path)
    home = Path.home()
    assert prof["agent"] == {"name": "PA", "language": "Japanese", "reply_max_lines": 8}
    assert prof["workspace"]["inbox"] == str(home / "pa" / "inbox")
    assert prof["workspace"]["cards"] == str(home / "pa" / "cards")
    assert prof["modules"] == {"cards": False, "sweep": True, "brief": False}
    assert prof["models"]["front"]["provider"] == "claudeAgent"
    assert prof["custom"] == {"kept": 1}


@pytest.mark.parametrize("text, message", [
    ("[agent]\nreply_max_lines = \"8\"", "reply_max_lines"),
    ("[agent]\nreply_max_lines = true", "reply_max_lines"),
    ("[agent]\nreply_max_lines = 0", "between 1 and 50"),
    ("[agent]\nname = \"\"", "name"),
    ("[agent]\nlanguage = \"\"\"Eng\nlish\"\"\"", "language"),
    ("[autonomy]\nlevel = \"yolo\"", "ask, trusted"),
    ("[autonomy]\nnotes = \"one\"", "notes"),
    ("[autonomy]\nnotes = [\"\"]", "notes"),
    ("[modules]\ncards = \"yes\"", "cards"),
    ("[services]\nlabel_prefix = \"has space\"", "label_prefix"),
    ("[models.worker]\nprovider = \"codex\"\nmodel = \"\"", "provider and model together"),
    ("[agent\n", "profile"),
])
def test_invalid_profiles_are_refused(text, message):
    with pytest.raises(profile.ProfileError, match=message):
        profile.parse(text)


def test_t3_bin_order(tmp_path, monkeypatch):
    prof = profile.parse("")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    on_path = bindir / "t3"
    on_path.write_text("#!/bin/sh\n")
    on_path.chmod(on_path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setenv("T3_BIN", "/opt/t3/bin/t3")
    assert profile.t3_bin(profile.parse('[t3]\nbin = "~/tools/t3"')) == str(Path.home() / "tools" / "t3")
    assert profile.t3_bin(prof) == "/opt/t3/bin/t3"
    monkeypatch.delenv("T3_BIN")
    assert profile.t3_bin(prof) == str(on_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert profile.t3_bin(prof) == str(Path.home() / ".local" / "bin" / "t3")


def test_t3_home(monkeypatch):
    assert profile.t3_home(profile.parse("")) == Path.home() / ".t3"
    monkeypatch.setenv("T3CODE_HOME", "/srv/t3")
    assert profile.t3_home(profile.parse("")) == Path("/srv/t3")
    assert profile.t3_home(profile.parse('[t3]\nbase_dir = "/data/t3"')) == Path("/data/t3")


def test_effort_option_by_provider():
    assert profile.effort_option("codex") == "reasoningEffort"
    assert profile.effort_option("codex_work") == "reasoningEffort"
    assert profile.effort_option("claudeAgent") == "effort"


@pytest.mark.parametrize("language, script", [
    ("Simplified Chinese", "Han"), ("中文", "Han"), ("Japanese", "Japanese"),
    ("Korean", "Hangul"), ("Russian", "Cyrillic"), ("Greek", "Greek"), ("Hebrew", "Hebrew"),
])
def test_non_latin_languages_have_a_script(language, script):
    assert profile.script_for(language)[0] == script


@pytest.mark.parametrize("language", ["English", "German", "Spanish", "Vietnamese", "Klingon"])
def test_latin_or_unknown_languages_are_not_checked(language):
    assert profile.script_for(language) is None
