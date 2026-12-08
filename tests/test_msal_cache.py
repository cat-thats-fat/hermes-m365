"""Real MSAL 1.39.0 with synthetic in-memory tokens and blocked sockets only."""

import base64
import json
import time

import httpx
import msal
import pytest

from hermes_m365.auth import create_auth
from hermes_m365.errors import M365Error
from hermes_m365.graph import Graph
from hermes_m365.runtime import Runtime
from hermes_m365.scopes import SCOPES
from hermes_m365.settings import Settings

TENANT = "11111111-1111-1111-1111-111111111111"
USER = "22222222-2222-2222-2222-222222222222"
CLIENT = "33333333-3333-3333-3333-333333333333"
OTHER = "44444444-4444-4444-4444-444444444444"
ENVIRONMENT = "login.microsoftonline.com"
TOKEN = "SYNTHETIC_OPAQUE_ACCESS_TOKEN_NOT_A_JWT"
HOME = USER + "." + TENANT


def settings():
    return Settings(tenant_id=TENANT, expected_user_id=USER, client_id=CLIENT)


def seed(cache, *, scopes=SCOPES, user=USER, tenant=TENANT, client=CLIENT, token=TOKEN):
    """MSAL's public cache insertion API, not a handcrafted cache-hit response."""
    client_info = (
        base64.urlsafe_b64encode(json.dumps({"uid": user, "utid": tenant}).encode())
        .decode()
        .rstrip("=")
    )
    cache.add(
        {
            "client_id": client,
            "scope": list(scopes),
            "token_endpoint": f"https://{ENVIRONMENT}/{tenant}/oauth2/v2.0/token",
            "grant_type": "authorization_code",
            "response": {
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": 3600,
                "client_info": client_info,
                "id_token_claims": {"tid": tenant, "oid": user},
            },
        }
    )


@pytest.fixture
def synthetic_auth(monkeypatch):
    assert msal.__version__ == "1.39.0"

    def discovery(url, http_client):
        assert url == f"https://{ENVIRONMENT}/{TENANT}/v2.0/.well-known/openid-configuration"
        return {
            "authorization_endpoint": f"https://{ENVIRONMENT}/{TENANT}/oauth2/v2.0/authorize",
            "token_endpoint": f"https://{ENVIRONMENT}/{TENANT}/oauth2/v2.0/token",
            "issuer": f"https://{ENVIRONMENT}/{TENANT}/v2.0",
        }

    monkeypatch.setattr(msal.authority, "tenant_discovery", discovery)
    monkeypatch.setattr(
        msal.application.ClientApplication, "_get_authority_aliases", lambda self, host: [host]
    )
    cache = msal.TokenCache()
    seed(cache)
    auth = create_auth(settings(), cache)

    # Any OAuth/HTTP activity beyond the mocked authority discovery is a test failure.
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected MSAL HTTP or interactive authentication")

    monkeypatch.setattr(auth.app.http_client, "get", forbidden)
    monkeypatch.setattr(auth.app.http_client, "post", forbidden)
    monkeypatch.setattr(auth.app, "acquire_token_interactive", forbidden)
    return auth, cache


def test_real_cache_hit_contract_and_bound_token(synthetic_auth):
    auth, _ = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    assert set(result) == {"access_token", "token_type", "expires_in", "token_source"}
    assert result["token_source"] == "cache"
    assert result["token_type"] == "Bearer"
    assert result["expires_in"] > 0
    assert auth.token() == TOKEN


@pytest.mark.parametrize("extra", ["Mail.Send", "Files.ReadWrite.All", "Chat.ReadWrite"])
def test_cache_scope_superset_denied(synthetic_auth, extra):
    auth, cache = synthetic_auth
    cache.remove_at(next(cache.search(cache.CredentialType.ACCESS_TOKEN)))
    seed(cache, scopes=SCOPES | {extra})
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "missing_scope"


@pytest.mark.parametrize(
    "field,value",
    [
        ("client_id", OTHER),
        ("realm", OTHER),
        ("environment", "login.evil.invalid"),
        ("home_account_id", OTHER + "." + TENANT),
        ("secret", "SYNTHETIC_UNRELATED_TOKEN"),
    ],
)
def test_result_cannot_borrow_unrelated_cache_metadata(synthetic_auth, monkeypatch, field, value):
    auth, cache = synthetic_auth
    # Capture the genuine MSAL response, then simulate metadata unavailable/changed
    # before validation. No acceptance based solely on token_source or requested scopes.
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    entry = next(cache.search(cache.CredentialType.ACCESS_TOKEN))
    cache.remove_at(entry)
    cache.modify(cache.CredentialType.ACCESS_TOKEN, entry, {**entry, field: value})
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_no_scope_metadata_is_not_accepted(synthetic_auth, monkeypatch):
    auth, cache = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    entry = next(cache.search(cache.CredentialType.ACCESS_TOKEN))
    cache.remove_at(entry)
    cache.modify(cache.CredentialType.ACCESS_TOKEN, entry, {**entry, "target": ""})
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "missing_scope"


@pytest.mark.parametrize(
    "claims",
    [
        {"tid": OTHER, "oid": USER},
        {"tid": TENANT, "oid": OTHER},
        {},
        None,
    ],
)
def test_explicit_wrong_or_malformed_claims_not_overridden_by_cache(
    synthetic_auth, monkeypatch, claims
):
    auth, _ = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    result["id_token_claims"] = claims
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "account_mismatch"
    assert len(auth.app.get_accounts()) == 1  # Keep the previously correct account.


@pytest.mark.parametrize("scope", ["Mail.Send", "", None, 42])
def test_explicit_bad_scopes_not_overridden_by_cache(synthetic_auth, monkeypatch, scope):
    auth, _ = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    result["scope"] = scope
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "missing_scope"


@pytest.mark.parametrize(
    "field,value",
    [
        ("local_account_id", OTHER),
        ("realm", OTHER),
        ("home_account_id", ""),
        ("environment", "login.evil.invalid"),
    ],
)
def test_bad_account_denied_before_silent_call(synthetic_auth, monkeypatch, field, value):
    auth, _ = synthetic_auth
    account = {**auth.account(), field: value}
    monkeypatch.setattr(auth.app, "get_accounts", lambda: [account])
    monkeypatch.setattr(
        auth.app,
        "acquire_token_silent",
        lambda *args, **kwargs: pytest.fail("Unbound account used"),
    )
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_interactive_validation_still_requires_claims_and_scopes(synthetic_auth):
    auth, _ = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    with pytest.raises(M365Error) as error:
        auth.validated(result)
    assert error.value.code == "account_mismatch"
    result["id_token_claims"] = {"tid": TENANT, "oid": USER}
    with pytest.raises(M365Error) as error:
        auth.validated(result)
    assert error.value.code == "missing_scope"


@pytest.mark.parametrize("me_id", [USER, OTHER])
def test_real_silent_cache_runtime_me_gate(synthetic_auth, tmp_path, me_id):
    auth, _ = synthetic_auth
    calls = []

    def graph_response(request):
        calls.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer " + TOKEN
        if request.url.path == "/v1.0/me":
            return httpx.Response(200, json={"id": me_id})
        assert me_id == USER, "Workload request before /me binding"
        assert request.url.path == "/v1.0/me/messages"
        return httpx.Response(200, json={"value": []})

    runtime = Runtime(
        settings(),
        tmp_path,
        graph=Graph(auth.token, transport=httpx.MockTransport(graph_response)),
        key=b"s" * 32,
    )
    runtime.auth = auth
    try:
        result = json.loads(
            runtime.handle("hermes_m365_mail", {"action": "search", "query": "synthetic"})
        )
        if me_id == USER:
            assert result["ok"] is True
            assert calls == ["/v1.0/me", "/v1.0/me/messages"]
        else:
            assert result["error"]["code"] == "account_mismatch"
            assert calls == ["/v1.0/me"]
            assert auth.app.get_accounts() == []
    finally:
        runtime.close()


def test_expired_cache_is_not_accepted(synthetic_auth):
    auth, cache = synthetic_auth
    entry = next(cache.search(cache.CredentialType.ACCESS_TOKEN))
    cache.modify(
        cache.CredentialType.ACCESS_TOKEN, entry, {"expires_on": str(int(time.time()) - 1)}
    )
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_full_response_validation_remains_available(synthetic_auth):
    auth, _ = synthetic_auth
    assert (
        auth.validated(
            {
                "access_token": TOKEN,
                "scope": " ".join(SCOPES),
                "id_token_claims": {"tid": TENANT, "oid": USER},
            }
        )
        == TOKEN
    )


@pytest.mark.parametrize(
    "scopes", [SCOPES - {"Mail.ReadWrite"}, SCOPES | {"https://evil.invalid/User.Read"}]
)
def test_incomplete_or_foreign_cache_targets_denied(synthetic_auth, monkeypatch, scopes):
    auth, cache = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    entry = next(cache.search(cache.CredentialType.ACCESS_TOKEN))
    cache.modify(cache.CredentialType.ACCESS_TOKEN, entry, {"target": " ".join(scopes)})
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "missing_scope"


def test_standard_scopes_are_allowed_in_actual_cache(synthetic_auth):
    auth, cache = synthetic_auth
    cache.remove_at(next(cache.search(cache.CredentialType.ACCESS_TOKEN)))
    seed(cache, scopes=SCOPES | {"openid", "profile", "offline_access", "email"})
    assert auth.token() == TOKEN


def test_ambiguous_account_denied(synthetic_auth, monkeypatch):
    auth, _ = synthetic_auth
    account = auth.account()
    monkeypatch.setattr(auth.app, "get_accounts", lambda: [account, account])
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_removed_account_cannot_use_metadata(synthetic_auth, monkeypatch):
    auth, _ = synthetic_auth
    original_silent = auth.app.acquire_token_silent

    def remove_during_silent(*args, **kwargs):
        result = original_silent(*args, **kwargs)
        monkeypatch.setattr(auth.app, "get_accounts", lambda: [])
        return result

    monkeypatch.setattr(auth.app, "acquire_token_silent", remove_during_silent)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_ambiguous_cache_metadata_denied(synthetic_auth):
    auth, cache = synthetic_auth
    seed(cache, scopes=SCOPES | {"Mail.Send"})  # Same token, conflicting target metadata.
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


@pytest.mark.parametrize(
    "field,value", [("access_token", ""), ("access_token", None), ("token_type", "POP")]
)
def test_invalid_silent_token_denied(synthetic_auth, monkeypatch, field, value):
    auth, _ = synthetic_auth
    result = auth.app.acquire_token_silent(sorted(SCOPES), account=auth.account())
    result[field] = value
    monkeypatch.setattr(auth.app, "acquire_token_silent", lambda *args, **kwargs: result)
    with pytest.raises(M365Error) as error:
        auth.token()
    assert error.value.code == "not_signed_in"


def test_real_silent_refresh_without_id_claims_uses_bound_metadata(synthetic_auth, monkeypatch):
    auth, cache = synthetic_auth
    cache.remove_at(next(cache.search(cache.CredentialType.ACCESS_TOKEN)))
    refresh = {
        "home_account_id": HOME,
        "environment": ENVIRONMENT,
        "client_id": CLIENT,
        "secret": "SYNTHETIC_REFRESH_TOKEN",
        "last_modification_time": str(int(time.time())),
    }
    cache.modify(cache.CredentialType.REFRESH_TOKEN, refresh, refresh)
    calls = []

    def post(url, **kwargs):
        assert url == f"https://{ENVIRONMENT}/{TENANT}/oauth2/v2.0/token"
        assert kwargs["data"]["grant_type"] == "refresh_token"
        assert kwargs["data"]["refresh_token"] == "SYNTHETIC_REFRESH_TOKEN"
        calls.append(url)
        client_info = (
            base64.urlsafe_b64encode(json.dumps({"uid": USER, "utid": TENANT}).encode())
            .decode()
            .rstrip("=")
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "access_token": TOKEN,
                "token_type": "Bearer",
                "expires_in": 3600,
                "scope": " ".join(SCOPES),
                "client_info": client_info,
            },
        )

    monkeypatch.setattr(auth.app.http_client, "post", post)
    assert auth.token() == TOKEN
    assert len(calls) == 1
    assert auth.token() == TOKEN  # The next call is a real cache hit, no second POST.
    assert len(calls) == 1
