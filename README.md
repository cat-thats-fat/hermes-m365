# Declan Hermes 365

Native, profile-bound Hermes plugin with a small delegated Microsoft Graph v1.0 core. **Offline implementation, not a connected account or production acceptance claim.** No Entra registration, OAuth, tenant access, live plugin enablement, commit or push is part of this build.

## Release state

- Eight native tools; 25 read actions and 10 write operations are implemented and exercised using a synthetic Graph transport with sockets disabled. Writes include real prepare/coordinator/executor/readback code, not success stubs.
- **Every production remote write is hard-gated off.** Inspected Hermes `ctx.dispatch_tool` does not inject the human callback required by `clarify` in Desktop/gateway mode. `scripts/host_contract.py` exercises that real host path in an isolated home. Unit-test approval injection is not human proof. There is no `approved` input or configuration override for this gate.
- Production runtime composition is functional: settings -> profile-specific Keychain cache -> silent MSAL -> `/me` identity check -> service. With no configuration it returns `not_configured`; with no sign-in it refuses. Import, registration, status and invalid requests do not sign in or contact Microsoft. Actual credentials, Conditional Access and tenant API behavior remain untested.

## Boundaries

| Workload | Reads | Prepared changes (currently host-disabled) |
|---|---|---|
| Mail | search, get, attachments, download_attachment | create_draft, reply_draft (including reply-all draft), update_draft, attach_file (<3 MiB) |
| Calendar | calendars, view, get, availability | create, update, cancel — own organizer single-instance events only |
| SharePoint | sites, drives, children, search, get, download | upload_new — configured destination alias only, conflictBehavior=fail, 25 MiB maximum |
| Teams | teams, channels, chats, messages (chat/channel), replies, get, search | none |
| To Do | lists, tasks, get, bounded local search | create, update (including completed/notStarted), personal nonshared lists only |

No Mail.Send, sendMail, message send/reply/replyAll/forward, Teams send, delete, permission-management, list creation, overwrite, recurring-series writes, shared mailbox/calendar/list access, raw HTTP tool or background sync. Calendar invitations/updates/cancellations **can send notifications without Mail.Send** and require separate exact individual approval once a supported host seam exists.

Microsoft content returned to Hermes can enter conversation history and its configured model provider. The plugin is not a sandbox against another same-user process. Delegated Mail.ReadWrite and site write grants are broader than this connector's draft-only/upload-new operations.

## Offline development

Python >=3.11; initial credential support is macOS only. Use this repository's isolated environment, never pip into the running Hermes environment.

```sh
unset PYTHONPATH PYTHONHOME  # prevent ambient packages shadowing this venv
uv sync --frozen
uv run --frozen pytest -q                    # --disable-socket is configured
uv run --frozen ruff check .
uv run --frozen mypy src/hermes_m365          # strict=true
uv run --frozen python scripts/check_manifest.py
uv run --frozen python scripts/check_clean_artifacts.py
uv run --frozen python scripts/contract_sources.py
uv build
uv run --frozen python scripts/package_plugin.py
```

`ops/offline-evidence.json` records actual commands/results. `ops/public-source-evidence.json` contains hashes and routes from public Microsoft documentation, not Graph acceptance. The initial plan's cryptography<50 was incompatible with the inspected Hermes security pin: this project now tests cryptography==50.0.1 and pydantic==2.13.4, matching that host. MSAL 1.39.0 permits cryptography<51.

## Distribution (requires separate installation approval)

Two alternatives; do not enable both:

1. **Self-contained directory artifact:** `dist/hermes-m365-native-0.1.0.zip`. Its native `__init__.py` imports its own bundled `.hermes_m365`; its manifest declares exact third-party dependencies. No source-worktree sys.path or unpublished hermes-m365 PyPI dependency is needed. Run real host doctor/validation on the extracted directory from outside this repository before a separately approved installation/PM admission. The generated directory lives under `dist/hermes-m365-native-0.1.0/`.
2. **Reviewed wheel:** `dist/hermes_m365-0.1.0-py3-none-any.whl`, with `hermes_agent.plugins` entry point. The source `hermes_plugin/` is a thin directory wrapper declaring hermes-m365==0.1.0 and requires that reviewed wheel installed in the target validation environment. The project uv.lock alone does not control Hermes's loader dependencies. This is not a command to modify the live runtime.

Hermes PM must admit any actual installation against core and other enabled plugins. Offline compatibility checks are not installation approval. Exact plugin settings are generated in `hermes_plugin/plugin.yaml`; no token/password setting exists. Configure tenant/client/user UUIDs, IANA display timezone, exact SharePoint hostnames, approved folder aliases, restricted existing source roots, artifact root and enabled services. All write flags default false and remain insufficient to bypass the release host gate.

## MCP server (read-only)

`hermes-m365-mcp` is a stdio MCP server over the same runtime as the native plugin. It lists six tools: `status`, `mail`, `calendar`, `sharepoint`, `teams` and `todo`. The write tools are not listed and are refused if called, so the write gate above is unchanged. Listing tools and `status` do not sign in or contact Microsoft. Like everything else here it has only run against the synthetic Graph transport.

It needs the optional extra (`hermes-m365[mcp]`, pinned to the `mcp` SDK version the inspected Hermes uses); the dev environment already includes it. The native plugin never imports the MCP module, and the self-contained native directory does not ship it. Enable the native plugin or the MCP server for a profile, not both.

Hermes configuration (not applied by this build; add it yourself when ready):

```yaml
mcp_servers:
  hermes-m365:
    command: "/absolute/path/to/hermes-m365/.venv/bin/python"
    args: ["-I", "-m", "hermes_m365.mcp_server", "--config", "/absolute/settings.json", "--profile", "/absolute/profile"]
```

Launch it with `python -I -m`, not the bare `hermes-m365-mcp` script: an inherited `PYTHONPATH` (the Nix one on this machine) shadows the pinned packages when the script is run directly, and `-I` ignores it. The venv records absolute paths, so re-run `uv sync --frozen` after moving or renaming this folder.

Hermes registers each tool as `mcp__<server>__<tool>`, with every character outside letters, digits and underscores in the server name replaced by an underscore. With the server named `hermes-m365` as above, that gives `mcp__hermes_m365__status`, `mcp__hermes_m365__mail` and so on. Settings are re-read on every call. Sign-in stays a human step with the CLI below, using the same `--config` and `--profile`.

## Human CLI (not executed during build)

A human prepares a strict JSON settings file and supplies an explicit absolute profile path. Never put a secret/token in that file, chat or a tool argument. The dedicated single-tenant public-client Entra application display name must be exactly **Declan Hermes 365**; no client secret. See `ops/entra-permissions.md` for scope/admin gates.

```sh
hermes-m365 --config /absolute/settings.json --profile /absolute/profile status
# Human-only TTY + disclosure + exact confirmation; MSAL owns PKCE/loopback:
hermes-m365 --config /absolute/settings.json --profile /absolute/profile login
# Explicitly requested /me network read:
hermes-m365 --config /absolute/settings.json --profile /absolute/profile status --verify-account
hermes-m365 --config /absolute/settings.json --profile /absolute/profile logout
```

Status is offline and explicitly says account/sign-in have not been checked. Logout filters only the bound account in this dedicated cache, clears its workload directory and rotates its proposal/cursor key. It is not tenant-wide consent revocation. No CLI command executes workload writes.

## Safety and recovery

- Proposals: 10-minute TTL, AES-GCM payloads, separate profile/account Keychain key, SQLite atomic claim, exact full Before/After. More than 12,000 preview characters is refused, never silently truncated.
- Identity/configuration, remote snapshots and staged digests are checked before and after direct confirmation. No atomic If-Match enforcement is claimed for mail/calendar/To Do; that remains a production write gate.
- Writes are never automatically retried. Successful response plus failed/mismatching readback is `applied_unverified`; uncertain delivery is `outcome_unknown`. Both are terminal for automated apply. Re-applying returns the saved result rather than mutating again. An unfinished `executing` proposal reports `outcome_unknown` on another apply and never replays. Opening another database connection does not rewrite an active execution. Apply claims the proposal before validation, and finalization requires the expected state, so a stale caller cannot erase another caller's result.
- For an unknown operation inspect the named resource/folder read-only, preserve the proposal ID and ask the human to reconcile. Do not create another reply draft, restart an upload or reissue a calendar invite to guess what happened. No automatic compensating deletion.
- Binary downloads are generated 0600 artifacts under an approved root, streamed with a hard byte limit; no base64 into the model. Uploads use staged bytes and SHA-256, sequential 3,276,800-byte chunks and independent download verification. Graph bearer credentials never go to capability hosts; redirect hosts must be exact configured SharePoint names.
- Pending bodies are encrypted; verified proposal ciphertext and staged bytes are removed. Ambiguous ciphertext/staged bytes are purged on the next workload initialization after seven days; no inactive background cleanup is installed. Artifacts are user-owned plaintext files and require user-managed retention. SQLite metadata/outcome resource IDs are not message bodies.
- Wire logs from httpx/httpcore are suppressed only in the connector's transport context so signed URLs and bearer headers cannot leak to DEBUG/INFO logs. Do not enable third-party wire instrumentation outside this protection.

## Unresolved acceptance gates

Supported Desktop direct-human callback dispatch, real Keychain persistence/refresh, consent/account binding, tenant Conditional Access, Selected-site upload-session permissions, endpoint concurrency semantics and actual calendar notification delivery. No Microsoft live checks have run. Shared/recurring operations and the other exclusions above are deliberately outside v1, not unfinished hidden actions. Host `get_config` exposes individual keys, not an enumerated settings root; strict validation covers every consumed settings value, while unrelated unknown host namespace keys cannot be enumerated by the public API.
