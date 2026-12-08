# Hermes Microsoft 365 native plugin

This standalone repository is the only implementation target. Azure application display name: Declan Hermes 365.

## Boundaries
- Mail reads and drafts only; no email-send scopes or endpoints.
- Calendar meeting invitations/updates/cancellations require direct explicit human approval for each change. Only own single-instance events in v1.
- SharePoint broad accessible reads, upload-new only to approved folder aliases. No overwrite/delete/permission changes.
- Teams read only. To Do own nonshared lists; approved task create/update/complete/reopen, no delete.
- Native Hermes adapter plus a read-only stdio MCP server (`hermes_m365/mcp_server.py`, six read tools, no write tools). No core patches. The plugin must never import the MCP module.
- Remote writes default off. Do not fabricate desktop approval verification or trust model-supplied approved flags.
- Uncertain mutations are not automatically retried. Record exact verification status.
- Native import and registration must not touch network, credentials or disk.

## Development
Use TDD, targeted changes and honest evidence. All workload tests use synthetic fixtures and blocked sockets; never present mock results as Microsoft acceptance. Dependencies in this repository's uv environment only; never mutate Hermes's runtime. New files via write_file, edits via patch. Ruff, strict mypy, pytest with sockets disabled, build/wheel checks and real Hermes doctor/validation in an isolated environment. Inspect the installed public Hermes plugin API before relying on it. Keep operational findings in ops/ rather than assistant memory.
