# Endpoint contract matrix

All authenticated paths are Graph v1.0, own /me mailbox only. These are public-contract mappings and synthetic offline evidence, NOT tenant acceptance. Exact request types are generated in `tool-schemas.json`. Selected-site upload support and atomic conditional updates remain live gates. No If-Match is emitted for mail/calendar/To Do: endpoint documentation inspected does not establish that header, so the release does not claim atomicity. Upload uses new-item conflictBehavior=fail, never unconditional replacement.

| Action | Method | Path | Delegated scopes | Source |
|---|---|---|---|---|
| `mail.search` | GET | `/me/messages` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/user-list-messages?view=graph-rest-1.0) |
| `mail.get` | GET | `/me/messages/{message_id}` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/message-get?view=graph-rest-1.0) |
| `mail.attachments` | GET | `/me/messages/{message_id}/attachments` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/message-list-attachments?view=graph-rest-1.0) |
| `mail.download_attachment` | GET | `/me/messages/{message_id}/attachments/{attachment_id} + /$value` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/attachment-get?view=graph-rest-1.0) |
| `mail.create_draft` | POST | `/me/messages` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/user-post-messages?view=graph-rest-1.0) |
| `mail.reply_draft` | POST | `/me/messages/{message_id}/createReply or createReplyAll` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/message-createreply?view=graph-rest-1.0) |
| `mail.update_draft` | PATCH | `/me/messages/{message_id}` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/message-update?view=graph-rest-1.0) |
| `mail.attach_file` | POST | `/me/messages/{message_id}/attachments` | Mail.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/message-post-attachments?view=graph-rest-1.0) |
| `calendar.calendars` | GET | `/me/calendars` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/user-list-calendars?view=graph-rest-1.0) |
| `calendar.view` | GET | `/me/calendars/{calendar_id}/calendarView` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/calendar-list-calendarview?view=graph-rest-1.0) |
| `calendar.get` | GET | `/me/calendars/{calendar_id}/events/{event_id}` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/event-get?view=graph-rest-1.0) |
| `calendar.availability` | POST (read-only) | `/me/calendar/getSchedule` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/calendar-getschedule?view=graph-rest-1.0) |
| `calendar.create` | POST | `/me/calendars/{calendar_id}/events` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/calendar-post-events?view=graph-rest-1.0) |
| `calendar.update` | PATCH | `/me/calendars/{calendar_id}/events/{event_id}` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/event-update?view=graph-rest-1.0) |
| `calendar.cancel` | POST | `/me/events/{event_id}/cancel` | Calendars.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/event-cancel?view=graph-rest-1.0) |
| `sharepoint.sites` | GET | `/sites?search={query}` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/site-search?view=graph-rest-1.0) |
| `sharepoint.drives` | GET | `/sites/{site_id}/drives` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/drive-list?view=graph-rest-1.0) |
| `sharepoint.children` | GET | `/drives/{drive_id}/items/{folder_id}/children` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/driveitem-list-children?view=graph-rest-1.0) |
| `sharepoint.search` | POST (read-only) | `/search/query [driveItem]` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/search-query?view=graph-rest-1.0) |
| `sharepoint.get` | GET | `/drives/{drive_id}/items/{item_id}` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/driveitem-get?view=graph-rest-1.0) |
| `sharepoint.download` | GET | `/drives/{drive_id}/items/{item_id}/content` | Sites.Read.All, Files.Read.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/driveitem-get-content?view=graph-rest-1.0) |
| `sharepoint.upload_new` | POST then PUT | `/drives/{drive_id}/items/{parent_id}:/{filename}:/createUploadSession; returned capability URL` | Sites.Selected (separate site write grant; endpoint support UNVERIFIED) | [Microsoft](https://learn.microsoft.com/en-us/graph/api/driveitem-createuploadsession?view=graph-rest-1.0) |
| `teams.teams` | GET | `/me/joinedTeams` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/user-list-joinedteams?view=graph-rest-1.0) |
| `teams.channels` | GET | `/teams/{team_id}/channels` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/channel-list?view=graph-rest-1.0) |
| `teams.chats` | GET | `/me/chats` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/chat-list?view=graph-rest-1.0) |
| `teams.messages` | GET | `/chats/{chat_id}/messages OR /teams/{team_id}/channels/{channel_id}/messages` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/chat-list-messages?view=graph-rest-1.0) |
| `teams.replies` | GET | `/teams/{team_id}/channels/{channel_id}/messages/{message_id}/replies` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/chatmessage-list-replies?view=graph-rest-1.0) |
| `teams.get` | GET | `corresponding chat or channel message path/{message_id}` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/chatmessage-get?view=graph-rest-1.0) |
| `teams.search` | POST (read-only) | `/search/query [chatMessage]` | Chat.Read, ChannelMessage.Read.All, Team.ReadBasic.All, Channel.ReadBasic.All | [Microsoft](https://learn.microsoft.com/en-us/graph/api/search-query?view=graph-rest-1.0) |
| `todo.lists` | GET | `/me/todo/lists` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todo-list-lists?view=graph-rest-1.0) |
| `todo.tasks` | GET | `/me/todo/lists/{list_id}/tasks` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todotasklist-list-tasks?view=graph-rest-1.0) |
| `todo.get` | GET | `/me/todo/lists/{list_id}/tasks/{task_id}` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todotask-get?view=graph-rest-1.0) |
| `todo.search` | GET (local bounded filter) | `/me/todo/lists/{list_id}/tasks` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todotasklist-list-tasks?view=graph-rest-1.0) |
| `todo.create` | POST | `/me/todo/lists/{list_id}/tasks` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todotasklist-post-tasks?view=graph-rest-1.0) |
| `todo.update` | PATCH | `/me/todo/lists/{list_id}/tasks/{task_id}` | Tasks.ReadWrite | [Microsoft](https://learn.microsoft.com/en-us/graph/api/todotask-update?view=graph-rest-1.0) |

## Contract corrections and evidence

- MSAL Extensions 1.3.1 KeychainPersistence inspected in the isolated venv: `signal_location, service_name, account_name`; load/save are OS Keychain operations, signal file contains no cache content. No plaintext persistence fallback.
- MSAL 1.39.0 interactive implementation inspected (not executed): `obtain_token_by_browser`, `redirect_uri=http://localhost:{port}` with port 0, MSAL owns PKCE. Reserved OIDC scopes are not passed explicitly.
- Microsoft createReply documentation explicitly supports comment although its generic request-body paragraph also says body not required. Only comment is supplied; no send/reply endpoint is used.
- Upload-session permission table lists Files.ReadWrite, not Sites.Selected; Selected support is therefore NOT asserted. No broader permission fallback exists.
- To Do update documentation says HTML body support only; task body_text is escaped and wrapped in a paragraph.
- Event update documentation warns about preserving the online meeting blob; existing event body editing is excluded.
- To Do search intentionally scans one provider page (<=50 tasks) per invocation, below the plan ceiling of five pages/200 scanned items; continuation survives even when no matches.
