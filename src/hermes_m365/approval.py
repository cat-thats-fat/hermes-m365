import json
from collections.abc import Callable
from typing import Any

APPROVE = "Approve this exact change"
CANCEL = "Cancel"
Dispatch = Callable[[str, dict[str, Any]], object]
# Hard release gate. No user/model setting can claim Desktop acceptance.
DESKTOP_DIRECT_HUMAN_PROVEN = False


def approved_response(raw: object) -> bool:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return False
    if not isinstance(raw, dict) or raw.get("outcome") != "submitted":
        return False
    rows = raw.get("responses")
    if not isinstance(rows, list) or len(rows) != 1:
        return False
    row = rows[0]
    return (
        isinstance(row, dict)
        and row.get("status") == "answered"
        and row.get("user_response") == APPROVE
    )


def confirm(dispatch: Dispatch, preview: str) -> bool:
    if not preview or len(preview) > 12000:
        return False
    try:
        return approved_response(
            dispatch(
                "clarify", {"questions": [{"question": preview, "choices": [CANCEL, APPROVE]}]}
            )
        )
    except Exception:
        return False
