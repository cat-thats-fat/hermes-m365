import os
import time

from hermes_m365.settings import Settings
from hermes_m365.transfers import Transfers
from hermes_m365.writes import preview


def test_old_staged_bytes_removed(tmp_path):
    state = tmp_path / "state"
    staged = state / "staged"
    staged.mkdir(parents=True)
    stale = staged / "old"
    stale.write_bytes(b"private")
    os.utime(stale, (time.time() - 8 * 86400,) * 2)
    keep = staged / "recent"
    keep.write_bytes(b"recent")
    transfer = Transfers(Settings(), state)
    try:
        assert not stale.exists()
        assert keep.exists()
    finally:
        transfer.close()


def test_preview_strips_remote_active_and_capability_data():
    plan = {
        "warning": "warn",
        "recipients": [],
        "before": {
            "body": {"contentType": "html", "content": "<p>safe</p><script>EVIL_SCRIPT</script>"},
            "@microsoft.graph.downloadUrl": "https://tenant.sharepoint.com/?sig=SECRET",
        },
        "payload": {},
    }
    rendered = preview(
        {"operation": "mail.update_draft", "body_text": "full exact text"}, plan, Settings()
    )
    assert "safe" in rendered and "full exact text" in rendered
    assert "EVIL_SCRIPT" not in rendered
    assert "sig=SECRET" not in rendered
