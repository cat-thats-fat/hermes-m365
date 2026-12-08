"""Synthetic Keychain backend; never opens the user's actual Keychain."""

import os

import msal_extensions
import pytest
from msal_extensions.persistence import PersistenceNotFound
from test_integration import CLIENT, TENANT, USER

from hermes_m365.auth import Auth
from hermes_m365.credentials import Credentials, identity
from hermes_m365.errors import M365Error
from hermes_m365.scopes import SCOPES, check_scopes
from hermes_m365.settings import Settings


def configured():
    return Settings(tenant_id=TENANT, client_id=CLIENT, expected_user_id=USER)


def test_keychain_identity_profile_and_account_bound(tmp_path, monkeypatch):
    calls = []
    values = {}

    class Fake:
        is_encrypted = True

        def __init__(self, signal_location, service_name=None, account_name=None):
            self.signal_location = signal_location
            self.key = (service_name, account_name)
            calls.append(self.key)

        def load(self):
            if self.key not in values:
                raise PersistenceNotFound(location="synthetic")
            return values[self.key]

        def save(self, value):
            values[self.key] = value

    monkeypatch.setattr(msal_extensions, "KeychainPersistence", Fake)
    one = Credentials(tmp_path / "profile-one", configured())
    two = Credentials(tmp_path / "profile-two", configured())
    assert identity(tmp_path / "profile-one", configured()) != identity(
        tmp_path / "profile-two", configured()
    )
    key = one.key()
    assert key == one.key() and len(key) == 32
    assert key != two.key()
    one.rotate_key()
    assert key != one.key()
    assert all(os.stat(path).st_mode & 0o777 == 0o600 for path in one.root.glob("*.signal"))
    assert len(set(calls)) == 2


def test_keychain_failure_no_plaintext_fallback(tmp_path, monkeypatch):
    class Locked:
        def __init__(self, *args, **kw):
            raise RuntimeError("SYNTHETIC secret backend failure")

    monkeypatch.setattr(msal_extensions, "KeychainPersistence", Locked)
    credentials = Credentials(tmp_path / "profile", configured())
    with pytest.raises(M365Error) as e:
        credentials.cache()
    assert e.value.code == "not_signed_in"
    assert not any(p.suffix in {".json", ".cache"} for p in credentials.root.iterdir())


def test_foreign_resource_scope_uri_rejected():
    scopes = " ".join("https://evil.invalid/" + s for s in SCOPES)
    with pytest.raises(M365Error):
        check_scopes(scopes)


def test_wrong_signin_does_not_remove_previous_right_account():
    good = {"local_account_id": USER, "realm": TENANT}
    wrong = {"local_account_id": "44444444-4444-4444-4444-444444444444", "realm": TENANT}

    class App:
        def __init__(self):
            self.removed = []

        def get_accounts(self):
            return [good, wrong]

        def remove_account(self, a):
            self.removed.append(a)

    app = App()
    auth = Auth(configured(), app)
    with pytest.raises(M365Error):
        auth.validated(
            {
                "access_token": "synthetic",
                "scope": " ".join(SCOPES),
                "id_token_claims": {"tid": TENANT, "oid": wrong["local_account_id"]},
            }
        )
    assert app.removed == [wrong]
