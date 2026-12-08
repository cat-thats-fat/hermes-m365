"""Thin native adapter; only public ctx APIs. Registration is offline and read-only."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from .catalog import schemas
from .errors import M365Error
from .runtime import Runtime
from .settings import Settings


class Context(Protocol):
    def register_tool(self, **kwargs: Any) -> Any: ...
    def register_skill(self, name: str, path: Path) -> Any: ...
    def get_config(self, key: str, default: Any = None) -> Any: ...
    def dispatch_tool(self, name: str, args: dict[str, Any], **kwargs: Any) -> str: ...


def settings_for(ctx: Context) -> Settings:
    # Never ask ctx for a blank/root key (host rejects it).
    missing = object()
    values = {}
    for name in Settings.model_fields:
        value = ctx.get_config(name, default=missing)
        if value is not missing:
            values[name] = value
    return Settings.model_validate(values)


def profile_home() -> Path:
    # Public Hermes helper, not a private callback/manager field.
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except ImportError:
        if "HERMES_HOME" in os.environ:
            return Path(os.environ["HERMES_HOME"])
        raise M365Error("not_configured") from None


def runtime_for(ctx: Context) -> Runtime:
    return Runtime(
        settings_for(ctx),
        profile_home(),
        dispatch=ctx.dispatch_tool,
        current_settings=lambda: settings_for(ctx),
    )


def register(ctx: Context) -> None:
    for name, schema in schemas().items():

        def handler(args: dict[str, Any], _name: str = name, **kwargs: Any) -> str:
            runtime = None
            try:
                runtime = runtime_for(ctx)
                return runtime.handle(_name, args, **kwargs)
            except ValidationError:
                return json.dumps(M365Error("invalid_input").result())
            except M365Error as e:
                return json.dumps(e.result())
            except Exception:
                return json.dumps(M365Error("verification_failed").result())
            finally:
                if runtime is not None:
                    runtime.close()

        ctx.register_tool(name=name, toolset="hermes_m365", schema=schema, handler=handler)
    ctx.register_skill("m365", Path(__file__).parent / "skills" / "m365" / "SKILL.md")
