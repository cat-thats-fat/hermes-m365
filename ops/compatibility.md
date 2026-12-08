# Compatibility and source corrections

## Native host contract

The inspected installed public source exposes register(ctx), ctx.register_tool, ctx.get_config, ctx.register_skill and ctx.dispatch_tool. Production code uses no private agent/callback/manager attributes and does not mutate Hermes core, configuration or enablement.

Actual isolated `PluginContext -> registry -> clarify` probing returned:

```json
{"error": "Clarify tool is not available in this execution context."}
```

The plan's statement that nested dispatch would carry human input is not true for the inspected callback-less Desktop/gateway path. `hermes_cli/plugins.py:674-683` forwards registry kwargs; `tools/clarify_tool.py` requires callback. No callback means no approval. The script validates the actual error shape, not an invented outcome=unavailable response. `DESKTOP_DIRECT_HUMAN_PROVEN=False` remains hard-coded; no settings/model argument bypass exists. No real Desktop interactive probe was authorized or performed. A supported host extension, separate review and direct-human acceptance are required before ANY production write.

## Distribution

The development wrapper depends on the reviewed hermes-m365==0.1.0 wheel in its validation interpreter. It does not make the source worktree magically importable in a fresh Hermes process. The built self-contained native directory instead imports its own `.hermes_m365`, with exact third-party dependency declarations. Both variants are checked through the actual host doctor and validate entry functions from a temporary HOME/HERMES_HOME and outside the repository. The helper intentionally bypasses CLI startup/PM activation; it calls the SAME `cmd_plugin_doctor(...,ci=True)` / `cmd_validate(...,as_json=True,install_deps=False)` implementations. It does not claim a full installed-Hermes CLI launch or PM admission. See real output in offline-evidence.json.

No direct URL dependency, production sys.path hack, external sidecar or live plugin installation was added. A read-only stdio MCP server was added on 2026-12-08 as an optional extra (`mcp==2.3.0`, the version the inspected Hermes pins); it exposes no write tools, is not imported by the native plugin, is excluded from the self-contained native directory and has not been added to any Hermes configuration. Wheel smoke testing installs the wheel in a new disposable uv venv, not the editable project, using frozen offline runtime dependencies and `uv pip check`.

## Locked dependency corrections

The plan bounded cryptography<50. The inspected Hermes pyproject pins cryptography==50.0.1 (security fixes) and pydantic==2.13.4 on Python 3.14. The package tests those exact versions, httpx==0.28.1, msal==1.39.0, msal-extensions==1.3.1. MSAL 1.39.0 accepts cryptography<51. This is a documented correction rather than silently forcing an incompatible/vulnerable host downgrade.

An inherited Nix PYTHONPATH initially shadowed some isolated packages (including MSAL 1.37.0 and cryptography 50.0.0) despite uv sync. Final evidence strips PYTHONPATH/PYTHONHOME and pytest checks actual module origins AND locked versions. Earlier exploratory green results are not the final lock proof. The locked MSAL Extensions exception class is `msal_extensions.persistence.PersistenceNotFound`, not exported at its package root; the implementation and fake-Keychain tests use the actual path. No real Keychain/credential/cache was read.

## Remaining limitations/gates

- Host human confirmation unavailable; all production writes remain disabled. No model/tool/CLI approval surrogate.
- No tenant/client/user configuration, OAuth, effective consent, Conditional Access, Selected grant, endpoint behavior or notification-delivery acceptance performed.
- Atomic If-Match support for mail/calendar/To Do is not established by inspected endpoint docs. Pre-read comparison is explicitly best effort; operation-specific review is required before future enablement.
- Public ctx.get_config cannot enumerate the entire settings namespace. Every consumed value and all supplied JSON/tool models are strict, but unknown unrelated host namespace keys cannot be detected through that API.
- Search corpus/index and shared-channel discovery are Microsoft-limited. To Do scans one provider page per call, under the plan's hard scan ceiling, with honest continuation.
- Seven-day encrypted/staged retention cleanup runs on the next initialized workload call, not while the plugin is unloaded. Guaranteed wall-clock deletion while inactive would require separately approved scheduled OS cleanup; no background task was installed.
- Calendar revision/display and all token/resource behavior are synthetic offline evidence only. macOS Keychain calls are implemented but real persistence, locked-store handling, silent renewal and sign-out require human acceptance after authorization.

Operational/reusable findings are stored in ops/offline-workflow.md, not the live Hermes profile.
