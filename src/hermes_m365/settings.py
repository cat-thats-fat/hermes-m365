from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from .models import Id, Strict

Service = Literal["mail", "calendar", "sharepoint", "teams", "todo"]


class Destination(Strict):
    alias: Id
    site_id: Id
    drive_id: Id
    folder_id: Id


class Settings(Strict):
    tenant_id: str | None = None
    client_id: str | None = None
    expected_user_id: str | None = None
    display_timezone: str = "America/Vancouver"
    sharepoint_hosts: list[str] = []
    upload_destinations: list[Destination] = []
    upload_source_roots: list[str] = []
    artifact_root: str | None = None
    enabled_services: list[Service] = ["mail", "calendar", "sharepoint", "teams", "todo"]
    enable_writes: bool = False
    mail_writes: bool = False
    calendar_writes: bool = False
    sharepoint_writes: bool = False
    todo_writes: bool = False
    max_file_bytes: int = Field(default=26214400, ge=1, le=26214400)

    @field_validator("tenant_id", "client_id", "expected_user_id")
    @classmethod
    def uuids(cls, value: str | None) -> str | None:
        if value is not None and str(UUID(value)) != value:
            raise ValueError("canonical UUID required")
        return value

    @field_validator("display_timezone")
    @classmethod
    def zone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

    @field_validator("sharepoint_hosts")
    @classmethod
    def hosts(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.sharepoint\.com", v) for v in values):
            raise ValueError("exact tenant SharePoint hostname required")
        return values

    @model_validator(mode="after")
    def paths(self) -> Settings:
        aliases = [d.alias for d in self.upload_destinations]
        if len(aliases) != len(set(aliases)):
            raise ValueError("duplicate alias")
        for root in self.upload_source_roots:
            p = Path(root)
            if (
                not p.is_absolute()
                or not p.is_dir()
                or p.is_symlink()
                or p.resolve() in {Path.home(), Path("/")}
            ):
                raise ValueError("explicit restricted source directory required")
        if self.artifact_root:
            p = Path(self.artifact_root)
            if not p.is_absolute() or p.is_symlink() or p.resolve() in {Path.home(), Path("/")}:
                raise ValueError("explicit artifact directory required")
        return self

    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()

    def configured(self) -> bool:
        return bool(self.tenant_id and self.client_id and self.expected_user_id)

    def writes_for(self, service: str) -> bool:
        return (
            self.enable_writes
            and service in self.enabled_services
            and bool(getattr(self, service + "_writes", False))
        )
