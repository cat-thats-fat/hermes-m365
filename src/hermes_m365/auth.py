from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from .errors import M365Error
from .logging_policy import private_transport_logs
from .scopes import SCOPES, check_scopes
from .settings import Settings


class MSALCache(Protocol):
    def search(
        self, credential_type: str, *, query: dict[str, str]
    ) -> Iterable[dict[str, Any]]: ...


class MSALApp(Protocol):
    token_cache: MSALCache

    def get_accounts(self) -> list[dict[str, Any]]: ...
    def acquire_token_silent(
        self, scopes: list[str], account: dict[str, Any]
    ) -> dict[str, Any] | None: ...
    def acquire_token_interactive(self, scopes: list[str], **kwargs: Any) -> dict[str, Any]: ...
    def remove_account(self, account: dict[str, Any]) -> None: ...


class Auth:
    def __init__(self, settings: Settings, app: MSALApp) -> None:
        self.settings = settings
        self.app = app

    def account(self) -> dict[str, Any]:
        accounts = [
            a
            for a in self.app.get_accounts()
            if a.get("local_account_id") == self.settings.expected_user_id
            and a.get("realm") == self.settings.tenant_id
        ]
        if len(accounts) != 1:
            raise M365Error("not_signed_in")
        account = accounts[0]
        if (
            account.get("environment") != "login.microsoftonline.com"
            or not isinstance(account.get("home_account_id"), str)
            or not account["home_account_id"]
        ):
            raise M365Error("not_signed_in")
        return account

    def cached_scope(self, token: str, account: dict[str, Any]) -> str:
        # MSAL 1.39 cache hits deliberately omit scope and id_token_claims. Bind
        # the exact returned opaque token to the selected MSAL account and this
        # client/tenant using its protected cache, never decoded JWT payloads or
        # the requested scopes (which do not reveal an over-scoped cache hit).
        if account != self.account():
            raise M365Error("not_signed_in")
        entries = list(
            self.app.token_cache.search(
                "AccessToken",
                query={
                    "client_id": str(self.settings.client_id),
                    "environment": account["environment"],
                    "realm": str(self.settings.tenant_id),
                    "home_account_id": account["home_account_id"],
                    "secret": token,
                },
            )
        )
        if len(entries) != 1 or entries[0].get("token_type", "Bearer") != "Bearer":
            raise M365Error("not_signed_in")
        scope = entries[0].get("target")
        if not isinstance(scope, str):
            raise M365Error("missing_scope")
        return scope

    def validated(
        self, result: dict[str, Any] | None, *, account: dict[str, Any] | None = None
    ) -> str:
        if not result or "access_token" not in result:
            raise M365Error("not_signed_in")
        token = result["access_token"]
        if (
            not isinstance(token, str)
            or not token
            or result.get("token_type", "Bearer") != "Bearer"
        ):
            raise M365Error("not_signed_in")
        # Interactive results must carry MSAL's ID-token claims. Silent results
        # may instead use the bound cache metadata below. Explicit contradictory
        # or malformed claims must never be masked by that fallback.
        if account is None or "id_token_claims" in result:
            claims = result.get("id_token_claims")
            if (
                not isinstance(claims, dict)
                or claims.get("tid") != self.settings.tenant_id
                or claims.get("oid") != self.settings.expected_user_id
            ):
                if isinstance(claims, dict) and claims.get("oid") and claims.get("tid"):
                    for a in self.app.get_accounts():
                        if (
                            a.get("local_account_id") == claims["oid"]
                            and a.get("realm") == claims["tid"]
                        ):
                            self.app.remove_account(a)
                raise M365Error("account_mismatch")
        if account is not None:
            check_scopes(self.cached_scope(token, account))
        if "scope" in result or account is None:
            scope = result.get("scope")
            if not isinstance(scope, str):
                raise M365Error("missing_scope")
            check_scopes(scope)
        return token

    @private_transport_logs()
    def token(self) -> str:
        try:
            account = self.account()
            result = self.app.acquire_token_silent(sorted(SCOPES), account=account)
            return self.validated(result, account=account)
        except M365Error:
            raise
        except Exception:
            raise M365Error("not_signed_in") from None

    @private_transport_logs()
    def login(self) -> None:
        self.validated(
            self.app.acquire_token_interactive(
                scopes=sorted(SCOPES), prompt="select_account", timeout=300
            )
        )

    @private_transport_logs()
    def logout(self) -> None:
        try:
            self.app.remove_account(self.account())
        except M365Error:
            pass


def create_auth(settings: Settings, cache: Any) -> Auth:
    from msal import PublicClientApplication

    if not settings.configured():
        raise M365Error("not_configured")
    with private_transport_logs():
        app = PublicClientApplication(
            settings.client_id,
            authority="https://login.microsoftonline.com/" + str(settings.tenant_id),
            token_cache=cache,
            enable_pii_log=False,
        )
    return Auth(settings, app)
