"""Shared result model and logging helper for all guardrails."""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field

logger = logging.getLogger("finbase.guardrails")

GuardAction = Literal["allow", "modify", "block"]


class GuardResult(BaseModel):
    """Standard outcome returned by every guardrail check."""

    guard: str
    action: GuardAction
    reason: str
    content: str = ""
    details: dict = Field(default_factory=dict)


def log_guard_event(result: GuardResult) -> GuardResult:
    """Log non-allow guardrail events (without raw sensitive text)."""
    if result.action != "allow":
        logger.warning(
            "guard=%s action=%s reason=%s details=%s",
            result.guard,
            result.action,
            result.reason,
            result.details,
        )
    return result
