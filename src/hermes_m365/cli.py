"""Human-only delegated sign-in. CLI never executes workload writes."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from pydantic import ValidationError

from .auth import create_auth
from .credentials import Credentials
from .errors import M365Error
from .graph import Graph
from .runtime import Runtime
from .settings import Settings

EXPOSURE = "Microsoft content returned by these tools can enter Hermes history and the configured model provider. Calendar APIs may send invitations without Mail.Send."


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hermes-m365")
    p.add_argument("--config", type=Path, required=True, help="Human-created JSON settings file")
    p.add_argument(
        "--profile", type=Path, required=True, help="Explicit active Hermes profile home"
    )
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("login", help="Human TTY only; interactive PKCE loopback sign-in")
    status = subs.add_parser("status", help="Offline by default")
    status.add_argument("--verify-account", action="store_true", help="Explicit /me network read")
    subs.add_parser("logout", help="Clear only this bound account's plugin-owned cache/state")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.profile.is_absolute() or not args.config.is_absolute():
        print(json.dumps(M365Error("invalid_input").result()))
        return 2
    if args.command == "login" and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        print("Login requires a direct human TTY; no cron/tool-triggered sign-in.")
        return 2
    try:
        settings = Settings.model_validate_json(args.config.read_text())
        if args.command == "status":
            runtime = Runtime(settings, args.profile)
            try:
                if args.verify_account:
                    runtime.initialize()
                    runtime.identity()
                    print(
                        json.dumps(
                            {
                                "ok": True,
                                "data": {
                                    "account_match": True,
                                    "user_id": settings.expected_user_id,
                                },
                            }
                        )
                    )
                else:
                    print(runtime.handle("hermes_m365_status", {}))
            finally:
                runtime.close()
            return 0
        if args.command == "login":
            print(EXPOSURE)
            if (
                input("Type 'Sign in to Declan Hermes 365' to continue: ")
                != "Sign in to Declan Hermes 365"
            ):
                raise M365Error("approval_denied")
            credentials = Credentials(args.profile, settings)
            auth = create_auth(settings, credentials.cache())
            auth.login()
            graph = Graph(auth.token)
            try:
                if graph.get("/me", {"$select": "id"}).get("id") != settings.expected_user_id:
                    auth.logout()
                    raise M365Error("account_mismatch")
            finally:
                graph.close()
            print(json.dumps({"ok": True, "data": {"account_match": True}}))
            return 0
        # Logout requires no authority discovery or network. Filter this dedicated cache by exact bound account.
        from msal import TokenCache

        credentials = Credentials(args.profile, settings)
        cache = credentials.cache()
        accounts = list(cache.search(TokenCache.CredentialType.ACCOUNT))
        for account in accounts:
            if (
                account.get("local_account_id") != settings.expected_user_id
                or account.get("realm") != settings.tenant_id
            ):
                continue
            home = account.get("home_account_id")
            for kind in [
                TokenCache.CredentialType.ACCESS_TOKEN,
                TokenCache.CredentialType.REFRESH_TOKEN,
                TokenCache.CredentialType.ID_TOKEN,
            ]:
                for item in list(cache.search(kind)):
                    if (
                        item.get("home_account_id") == home
                        and item.get("client_id") == settings.client_id
                    ):
                        cache.modify(kind, item)
            cache.remove_account(account)
        # Plugin-owned directory only; no other profile or application storage.
        state = credentials.root / "workload"
        if state.is_symlink():
            raise M365Error("unsafe_path")
        if state.exists():
            shutil.rmtree(state)
        credentials.rotate_key()
        print(json.dumps({"ok": True, "data": {"signed_out": True, "local_state_cleared": True}}))
        return 0
    except (OSError, ValidationError):
        print(json.dumps(M365Error("invalid_input").result()))
        return 2
    except M365Error as e:
        print(json.dumps(e.result()))
        return 2
    except Exception:
        print(json.dumps(M365Error("not_signed_in").result()))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
