import json

from hermes_m365.catalog import manifest, schemas
from hermes_m365.cli import main
from hermes_m365.plugin import register


class Context:
    def __init__(self):
        self.tools = {}
        self.skills = []
        self.reads = []

    def register_tool(self, **kwargs):
        self.tools[kwargs["name"]] = kwargs

    def register_skill(self, *args):
        self.skills.append(args)

    def get_config(self, key, default=None):
        self.reads.append(key)
        return default

    def dispatch_tool(self, *args):
        raise AssertionError("registration must not dispatch")


def test_registration_offline_and_manifest_exact(tmp_path, monkeypatch):
    home = tmp_path / "untouched"
    monkeypatch.setenv("HERMES_HOME", str(home))
    c = Context()
    register(c)
    assert set(c.tools) == set(manifest()["provides_tools"])
    assert len(c.tools) == 8
    assert not c.reads
    assert not home.exists()
    assert c.skills
    result = json.loads(c.tools["hermes_m365_status"]["handler"]({}, session_id="s", task_id="t"))
    assert result["ok"] and result["data"]["writes_enabled"] is False
    assert not home.exists()


def test_handler_preserves_all_context(monkeypatch, tmp_path):
    import hermes_m365.plugin as p

    calls = []

    class Fake:
        def handle(self, name, args, **kw):
            calls.append((name, args, kw))
            return "{}"

        def close(self):
            pass

    monkeypatch.setattr(p, "runtime_for", lambda ctx: Fake())
    c = Context()
    register(c)
    c.tools["hermes_m365_mail"]["handler"](
        {"action": "get", "message_id": "x"}, session_id="s", task_id="t", additive="future"
    )
    assert calls[0][2] == {"session_id": "s", "task_id": "t", "additive": "future"}


def test_schema_no_authorization_bypass():
    names = set(schemas())
    assert len(names) == 8
    for schema in schemas().values():
        body = json.dumps(schema)
        assert '"approved"' not in body and '"url"' not in body and '"method"' not in body


def test_cli_login_requires_tty(tmp_path, capsys):
    config = tmp_path / "settings.json"
    config.write_text("{}")
    assert main(["--config", str(config), "--profile", str(tmp_path), "login"]) == 2
    assert "human" in capsys.readouterr().out


def test_cli_status_offline(tmp_path, capsys):
    config = tmp_path / "settings.json"
    config.write_text("{}")
    assert main(["--config", str(config), "--profile", str(tmp_path / "profile"), "status"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["data"]["configured"]
    assert not (tmp_path / "profile").exists()
