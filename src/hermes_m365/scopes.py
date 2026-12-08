from .errors import M365Error

SCOPES = frozenset(
    {
        "User.Read",
        "Mail.ReadWrite",
        "Calendars.ReadWrite",
        "Sites.Read.All",
        "Files.Read.All",
        "Sites.Selected",
        "Team.ReadBasic.All",
        "Channel.ReadBasic.All",
        "Chat.Read",
        "ChannelMessage.Read.All",
        "Tasks.ReadWrite",
    }
)
STANDARD = frozenset({"openid", "profile", "offline_access", "email"})


def check_scopes(scope: str, required: frozenset[str] = SCOPES) -> None:
    parts = scope.split()
    if any("/" in s and not s.startswith("https://graph.microsoft.com/") for s in parts):
        raise M365Error("missing_scope")
    granted = {s.removeprefix("https://graph.microsoft.com/").casefold() for s in parts}
    allowed = {s.casefold() for s in SCOPES | STANDARD}
    if granted - allowed or not {s.casefold() for s in required} <= granted:
        raise M365Error("missing_scope")
