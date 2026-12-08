"""Production composition root. No authentication or disk work until invocation."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .approval import DESKTOP_DIRECT_HUMAN_PROVEN, Dispatch
from .auth import Auth, create_auth
from .calendar import Calendar
from .credentials import Credentials, identity
from .errors import M365Error
from .graph import Graph
from .journal import Journal
from .mail import Mail
from .models import Apply, Empty, parse_read, parse_write
from .paging import Cursors
from .service import Service
from .settings import Settings
from .sharepoint import Sharepoint
from .teams import Teams
from .todo import Todo
from .transfers import Transfers
from .writes import Coordinator

SERVICES: dict[str, type[Service]] = {
    "mail": Mail,
    "calendar": Calendar,
    "sharepoint": Sharepoint,
    "teams": Teams,
    "todo": Todo,
}


class Runtime:
    def __init__(
        self,
        settings: Settings,
        profile: Path,
        *,
        graph: Graph | None = None,
        key: bytes | None = None,
        dispatch: Dispatch | None = None,
        approval_ready: bool = DESKTOP_DIRECT_HUMAN_PROVEN,
        current_settings: Callable[[], Settings] | None = None,
        transfers: Transfers | None = None,
    ) -> None:
        self.settings = settings
        self.profile = profile.resolve()
        self.graph = graph
        self.key = key
        self.dispatch = dispatch
        self.approval_ready = approval_ready
        self.current_settings = current_settings or (lambda: self.settings)
        self.transfers = transfers
        self.auth: Auth | None = None
        self.journal: Journal | None = None
        self.cursors: Cursors | None = None
        self.me: dict[str, Any] = {}

    def initialize(self) -> None:
        if self.journal is not None:
            return
        if not self.settings.configured():
            raise M365Error("not_configured")
        if self.graph is None:
            creds = Credentials(self.profile, self.settings)
            self.auth = create_auth(self.settings, creds.cache())
            self.graph = Graph(self.auth.token)
            self.key = creds.key()
        if self.key is None:
            raise M365Error("not_signed_in")
        binding = (
            str(self.profile)
            + "/"
            + str(self.settings.tenant_id)
            + "/"
            + str(self.settings.expected_user_id)
            + "/"
            + self.settings.fingerprint()
        )
        state = (
            self.profile
            / "plugin-data"
            / "hermes-m365"
            / identity(self.profile, self.settings)
            / "workload"
        )
        self.cursors = Cursors(self.key, binding)
        self.journal = Journal(state / "proposals.sqlite", self.key, binding)
        if self.transfers is None:
            self.transfers = Transfers(self.settings, state)

    def identity(self) -> None:
        assert self.graph is not None
        self.me = self.graph.get("/me", {"$select": "id,mail,userPrincipalName"})
        if self.me.get("id") != self.settings.expected_user_id:
            if self.auth:
                self.auth.logout()
            raise M365Error("account_mismatch")

    def coordinator(self) -> Coordinator:
        assert self.graph and self.journal and self.transfers
        return Coordinator(
            self.graph,
            self.journal,
            self.settings,
            self.transfers,
            self.identity,
            lambda: self.current_settings().fingerprint(),
            self.dispatch,
            self.approval_ready,
        )

    def handle(self, name: str, args: dict[str, Any], **kwargs: Any) -> str:
        try:
            if name == "hermes_m365_status":
                Empty.model_validate(args)
                return json.dumps(
                    {
                        "ok": True,
                        "data": {
                            "configured": self.settings.configured(),
                            "signed_in": "not_checked_offline",
                            "account_match": "not_checked_offline",
                            "enabled_services": self.settings.enabled_services,
                            "writes_enabled": False
                            if not self.approval_ready
                            else self.settings.enable_writes,
                            "blocked_reasons": [
                                "Desktop direct-human approval path has not been proven; workload writes are disabled."
                            ]
                            if not self.approval_ready
                            else [],
                        },
                    }
                )
            if name == "hermes_m365_prepare_write":
                model = parse_write(args)
                service = str(model.model_dump()["operation"]).split(".")[0]
            elif name == "hermes_m365_apply_write":
                model = Apply.model_validate(args)
                service = ""
                if not self.approval_ready:
                    raise M365Error("approval_unavailable")
            else:
                service = name.removeprefix("hermes_m365_")
                if service not in SERVICES:
                    raise M365Error("unsupported_operation")
                model = parse_read(service, args)
            if service and service not in self.settings.enabled_services:
                raise M365Error("unsupported_operation")
            self.initialize()
            if name == "hermes_m365_apply_write":
                return json.dumps(self.coordinator().apply(str(model.model_dump()["proposal_id"])))
            self.identity()
            assert self.graph and self.cursors and self.transfers
            workload = SERVICES[service](
                self.graph, self.settings, self.cursors, self.transfers, self.me
            )
            data = model.model_dump(exclude_unset=True)
            # Creates and reads get explicit defaults; patch payloads preserve omitted fields.
            if name != "hermes_m365_prepare_write" or data.get("operation") not in {
                "mail.update_draft",
                "calendar.update",
                "todo.update",
            }:
                data = model.model_dump()
            result = (
                self.coordinator().prepare(data, workload.prepare(data))
                if name == "hermes_m365_prepare_write"
                else workload.read(data)
            )
            return json.dumps(result)
        except ValidationError:
            return json.dumps(M365Error("invalid_input").result())
        except M365Error as e:
            return json.dumps(e.result())
        except Exception:
            # A durable-outcome/storage error after claim must never look safe to repeat.
            code = "outcome_unknown" if name == "hermes_m365_apply_write" else "verification_failed"
            return json.dumps(M365Error(code).result())

    def close(self) -> None:
        if self.graph:
            self.graph.close()
        if self.journal:
            self.journal.close()
        if self.transfers:
            self.transfers.close()
