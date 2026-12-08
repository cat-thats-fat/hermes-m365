import os
import time

import pytest
from msal import TokenCache

from hermes_m365.auth import Auth
from hermes_m365.errors import M365Error
from hermes_m365.journal import Journal
from hermes_m365.paging import Cursors
from hermes_m365.scopes import SCOPES
from hermes_m365.settings import Settings
from hermes_m365.transfers import Transfers


def test_sensitive_proposal_is_encrypted_and_single_use(tmp_path):
    db = tmp_path / "state.sqlite"
    j = Journal(db, b"a" * 32, "profile/account")
    pid = j.save({"operation": "mail.create_draft", "body_text": "SYNTHETIC_PRIVATE_BODY"})
    assert b"SYNTHETIC_PRIVATE_BODY" not in db.read_bytes()
    assert j.load(pid)["body_text"] == "SYNTHETIC_PRIVATE_BODY"
    assert j.transition(pid, "prepared", "executing")
    assert not j.transition(pid, "prepared", "executing")
    j.close()
    j = Journal(db, b"a" * 32, "profile/account")
    assert j.state(pid) == "executing"
    with pytest.raises(M365Error) as error:
        j.prior(pid)
    assert error.value.code == "outcome_unknown"
    assert not j.transition(pid, "prepared", "executing")
    wrong = Journal(db, b"a" * 32, "other-account")
    with pytest.raises(M365Error):
        wrong.load(pid)


def test_cursor_bound_and_private():
    c = Cursors(b"x" * 32, "p/a")
    token = c.encode(
        "mail/search/q", {"url": "https://graph.microsoft.com/v1.0/me/messages?$skiptoken=SECRET"}
    )
    assert "SECRET" not in token
    assert c.decode(token, "mail/search/q")["url"].endswith("SECRET")
    with pytest.raises(M365Error):
        c.decode(token, "other")
    with pytest.raises(M365Error):
        Cursors(b"x" * 32, "other").decode(token, "mail/search/q")


def test_staging_freezes_and_path_safety(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    f = source / "a.txt"
    f.write_bytes(b"before")
    artifacts = tmp_path / "artifacts"
    t = Transfers(
        Settings(upload_source_roots=[str(source)], artifact_root=str(artifacts)),
        tmp_path / "private",
    )
    staged = t.stage(str(f), "a.txt")
    f.write_bytes(b"after")
    assert t.staged_bytes(staged) == b"before"
    with pytest.raises(M365Error):
        t.stage(str(f), "../evil")
    link = source / "link"
    link.symlink_to(f)
    with pytest.raises(M365Error):
        t.stage(str(link), "a")
    result = t.artifact([b"abc"], "text/plain")
    assert os.stat(result["path"]).st_mode & 0o777 == 0o600
    assert result["byte_count"] == 3
    assert str(artifacts) in result["path"]


def test_stream_size_enforced(tmp_path):
    t = Transfers(
        Settings(artifact_root=str(tmp_path / "artifacts"), max_file_bytes=2), tmp_path / "state"
    )
    with pytest.raises(M365Error):
        t.artifact([b"a", b"bc"], "text/plain")
    assert not list((tmp_path / "artifacts").iterdir())


class FakeMSAL:
    def __init__(self, result):
        self.result = result
        self.removed = []
        self.calls = []
        self.token_cache = TokenCache()
        if "access_token" in result:
            entry = {
                **self.get_accounts()[0],
                "client_id": "33333333-3333-3333-3333-333333333333",
                "secret": result["access_token"],
                "target": result.get("scope", ""),
                "token_type": "Bearer",
                "expires_on": str(int(time.time()) + 3600),
            }
            self.token_cache.modify("AccessToken", entry, entry)

    def get_accounts(self):
        return [
            {
                "local_account_id": "22222222-2222-2222-2222-222222222222",
                "realm": "11111111-1111-1111-1111-111111111111",
                "environment": "login.microsoftonline.com",
                "home_account_id": "synthetic-home-account",
            }
        ]

    def acquire_token_silent(self, scopes, account):
        self.calls.append((scopes, account))
        return self.result

    def remove_account(self, account):
        self.removed.append(account)


def settings():
    return Settings(
        tenant_id="11111111-1111-1111-1111-111111111111",
        client_id="33333333-3333-3333-3333-333333333333",
        expected_user_id="22222222-2222-2222-2222-222222222222",
    )


def test_auth_silent_and_identity_binding():
    s = settings()
    result = {
        "access_token": "SYNTHETIC",
        "scope": " ".join(SCOPES),
        "id_token_claims": {"tid": s.tenant_id, "oid": s.expected_user_id},
    }
    msal = FakeMSAL(result)
    auth = Auth(s, msal)
    assert auth.token() == "SYNTHETIC"
    assert set(msal.calls[0][0]) == SCOPES
    result["id_token_claims"]["tid"] = "wrong"
    with pytest.raises(M365Error) as e:
        auth.token()
    assert e.value.code == "account_mismatch"
    assert not msal.removed  # Wrong-tenant result must not remove the prior correct account.
    with pytest.raises(M365Error):
        Auth(s, FakeMSAL({"error": "interaction_required"})).token()
