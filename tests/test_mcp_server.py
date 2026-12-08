"""MCP adapter: read tools only, same runtime, offline until a workload call."""

import json
import subprocess
import sys

import anyio
import httpx
import pytest
import pytest_socket
from mcp import Client
from test_integration import CLIENT, READS, TENANT, USER, Server

from hermes_m365 import mcp_server
from hermes_m365.catalog import schemas
from hermes_m365.graph import Graph
from hermes_m365.runtime import Runtime

CONFIGURED = {"tenant_id": TENANT, "client_id": CLIENT, "expected_user_id": USER}


def write_config(tmp_path, **values):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(values))
    return path


def synthetic_factory(server, built):
    def factory(settings, profile):
        graph = Graph(
            lambda: "synthetic", transport=httpx.MockTransport(server), sleep=lambda _: None
        )
        runtime = Runtime(settings, profile, graph=graph, key=b"k" * 32)
        built.append(runtime)
        return runtime

    return factory


def test_lists_only_read_tools_with_catalog_schemas():
    listed = {tool.name: tool for tool in mcp_server.tools()}
    assert list(listed) == ["status", "mail", "calendar", "sharepoint", "teams", "todo"]
    catalog = schemas()
    for name, tool in listed.items():
        assert tool.input_schema == catalog["hermes_m365_" + name]["parameters"]
        assert tool.description == catalog["hermes_m365_" + name]["description"]
        assert tool.annotations.destructive_hint is False
    assert listed["teams"].annotations.read_only_hint is True
    # Download actions write a local artifact, so these are not declared read-only.
    assert listed["mail"].annotations.read_only_hint is False
    assert listed["sharepoint"].annotations.read_only_hint is False


@pytest.mark.parametrize(
    "name", ["prepare_write", "apply_write", "hermes_m365_apply_write", "hermes_m365_mail", ""]
)
def test_write_and_unknown_tools_never_reach_the_runtime(tmp_path, name):
    def factory(settings, profile):
        raise AssertionError("runtime must not be built")

    config = write_config(tmp_path, **CONFIGURED)
    result = json.loads(mcp_server.call(name, {}, config, tmp_path / "profile", factory))
    assert result["error"]["code"] == "unsupported_operation"
    assert not (tmp_path / "profile").exists()


def test_missing_config_is_not_configured_and_touches_nothing(tmp_path):
    profile = tmp_path / "profile"
    for name in ["status", "mail"]:
        result = json.loads(mcp_server.call(name, {}, tmp_path / "absent.json", profile))
        assert result["error"]["code"] == "not_configured"
    assert not profile.exists()


def test_malformed_or_unknown_settings_are_invalid_input(tmp_path):
    for content in ["{", json.dumps({"tenant_id": "not-a-uuid"}), json.dumps({"surprise": 1})]:
        config = tmp_path / "settings.json"
        config.write_text(content)
        result = json.loads(mcp_server.call("status", {}, config, tmp_path / "profile"))
        assert result["error"]["code"] == "invalid_input"


def test_status_is_offline_and_reports_writes_off(tmp_path):
    profile = tmp_path / "profile"
    config = write_config(tmp_path, **CONFIGURED, enable_writes=True, mail_writes=True)
    result = json.loads(mcp_server.call("status", {}, config, profile))
    assert result["ok"]
    assert result["data"]["configured"] is True
    assert result["data"]["writes_enabled"] is False
    assert result["data"]["signed_in"] == "not_checked_offline"
    assert not profile.exists()


def test_unconfigured_read_refuses_before_credentials(tmp_path):
    profile = tmp_path / "profile"
    config = write_config(tmp_path)
    result = json.loads(
        mcp_server.call("mail", {"action": "get", "message_id": "m"}, config, profile)
    )
    assert result["error"]["code"] == "not_configured"
    assert not profile.exists()


@pytest.mark.parametrize("service,args", READS)
def test_every_read_goes_through_the_shared_runtime(tmp_path, service, args):
    server, built = Server(), []
    config = write_config(tmp_path, **CONFIGURED)
    raw = mcp_server.call(
        service, args, config, tmp_path / "profile", synthetic_factory(server, built)
    )
    result = json.loads(raw)
    assert result["ok"], result
    assert result["source"]["workload"] == service
    assert not mcp_server.failed(raw)
    assert all(
        req.method == "GET"
        or req.url.path in {"/v1.0/search/query", "/v1.0/me/calendar/getSchedule"}
        for req in server.calls
    )
    assert len(built) == 1 and built[0].approval_ready is False and built[0].dispatch is None


def test_runtime_is_closed_after_each_call(tmp_path):
    closed = []

    class Fake:
        def handle(self, name, args):
            raise RuntimeError("boom")

        def close(self):
            closed.append(True)

    config = write_config(tmp_path, **CONFIGURED)
    result = json.loads(
        mcp_server.call("mail", {}, config, tmp_path / "profile", lambda s, p: Fake())
    )
    assert result["error"]["code"] == "verification_failed"
    assert closed == [True]


@pytest.fixture
def unix_sockets_only():
    # asyncio's event loop needs a local socketpair; network sockets stay blocked.
    pytest_socket.enable_socket()
    pytest_socket.disable_socket(allow_unix_socket=True)


def test_protocol_round_trip(tmp_path, unix_sockets_only):
    server, built = Server(), []
    config = write_config(tmp_path, **CONFIGURED)
    app = mcp_server.build_server(config, tmp_path / "profile", synthetic_factory(server, built))

    async def exercise():
        async with Client(app, raise_exceptions=True) as client:
            listed = await client.list_tools()
            ok = await client.call_tool("teams", {"action": "chats"})
            bad = await client.call_tool("teams", {"action": "post", "text": "hi"})
            write = await client.call_tool("apply_write", {"proposal_id": "a" * 32})
            return listed, ok, bad, write

    listed, ok, bad, write = anyio.run(exercise)
    assert [tool.name for tool in listed.tools] == list(mcp_server.TOOLS)
    assert ok.is_error is False
    assert json.loads(ok.content[0].text)["source"]["workload"] == "teams"
    assert bad.is_error is True
    assert json.loads(bad.content[0].text)["error"]["code"] == "invalid_input"
    assert write.is_error is True
    assert json.loads(write.content[0].text)["error"]["code"] == "unsupported_operation"
    assert all(req.method == "GET" for req in server.calls)


def test_native_plugin_does_not_import_the_mcp_sdk():
    code = (
        "import sys, hermes_m365.plugin, hermes_m365.cli;"
        "assert not [m for m in sys.modules if m == 'mcp' or m.startswith(('mcp.', 'mcp_types'))]"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True)


def test_cli_requires_absolute_paths(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        mcp_server.main(["--config", "settings.json", "--profile", str(tmp_path)])
    assert exit_info.value.code == 2
