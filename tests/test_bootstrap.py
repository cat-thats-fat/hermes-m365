import importlib


def test_import_has_no_side_effects(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERMES_HOME", str(home / ".hermes"))
    importlib.import_module("hermes_m365")
    assert not home.exists()
