# Administrator setup — NOT performed

App display name: **Declan Hermes 365**. Single-tenant public client, no client secret, delegated authorization-code PKCE with MSAL loopback `http://localhost`. Require canonical tenant, client and expected user object UUIDs. Never use common/organizations or credentials from another product. Confirm current Conditional Access supports the loopback public-client flow. No device-code/password/client-credentials fallback.

Exact workload scopes:
- User.Read
- Mail.ReadWrite (broader than draft-only; connector policy narrows it)
- Calendars.ReadWrite (can send invitations/updates/cancellations)
- Sites.Read.All, Files.Read.All (permission-trimmed accessible document-library reads)
- Sites.Selected (separate administrator write grant for approved upload site collections)
- Team.ReadBasic.All, Channel.ReadBasic.All, Chat.Read, ChannelMessage.Read.All
- Tasks.ReadWrite (connector limits own nonshared lists)

MSAL decorates OIDC/offline scopes; application code does not pass reserved scopes. Effective result scopes must contain the exact workload set with only recognized standard OIDC extras. Any other scope is refused, including Mail.Send, Mail.Send.Shared, Files.ReadWrite, Files.ReadWrite.All, Sites.ReadWrite.All, Chat.ReadWrite, ChatMessage.Send, ChannelMessage.Send or directory writes.

Selected grants require consent AND administrator resource assignment. Plugin never grants itself access or invokes /permissions. Upload-session documentation does not explicitly list Sites.Selected; prove this grant in the actual tenant before enabling upload writes. A refusal is a blocker, never a request to silently broaden grants. Site writes are broader than an upload-new folder policy; aliases/new-name conflict constraints are connector enforcement.

Before registration, present Before/After listing app, IDs, delegated scopes, exact site/folder grants, local paths and all write flags false. Obtain separate approval for Entra mutations, installing/enabling the plugin and sign-in. Read back actual effective consent/resource assignments with an authorized admin view; consent screens are not proof. Human supplies fixtures and exact per-write Desktop approval after the host gate is resolved.
