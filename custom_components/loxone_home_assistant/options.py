"""Shared option helpers for the Loxone integration."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_INTERCOM_MOTION_CLIP_DURATION,
    CONF_INTERCOM_MOTION_HOLD,
    CONF_INTERCOM_MOTION_RECORDING,
    CONF_INTERCOM_MOTION_SENSITIVITY,
    DEFAULT_INTERCOM_MOTION_CLIP_DURATION,
    DEFAULT_INTERCOM_MOTION_HOLD,
    DEFAULT_INTERCOM_MOTION_RECORDING,
    DEFAULT_INTERCOM_MOTION_SENSITIVITY,
    INTERCOM_MOTION_CLIP_DURATION_RANGE,
    INTERCOM_MOTION_HOLD_RANGE,
    INTERCOM_MOTION_SENSITIVITIES,
)


@dataclass(frozen=True, slots=True)
class IntercomMotionOptions:
    """Motion recording settings shared by the options form and video worker."""

    enabled: bool = DEFAULT_INTERCOM_MOTION_RECORDING
    sensitivity: str = DEFAULT_INTERCOM_MOTION_SENSITIVITY
    hold_seconds: int = DEFAULT_INTERCOM_MOTION_HOLD
    clip_duration: int = DEFAULT_INTERCOM_MOTION_CLIP_DURATION

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> IntercomMotionOptions:
        """Read stored settings, retaining the original behavior for older entries."""
        sensitivity = options.get(CONF_INTERCOM_MOTION_SENSITIVITY)
        if sensitivity not in INTERCOM_MOTION_SENSITIVITIES:
            sensitivity = DEFAULT_INTERCOM_MOTION_SENSITIVITY
        return cls(
            enabled=option_enabled(
                options.get(CONF_INTERCOM_MOTION_RECORDING), DEFAULT_INTERCOM_MOTION_RECORDING
            ),
            sensitivity=sensitivity,
            hold_seconds=_motion_seconds(
                options.get(CONF_INTERCOM_MOTION_HOLD),
                INTERCOM_MOTION_HOLD_RANGE,
                DEFAULT_INTERCOM_MOTION_HOLD,
            ),
            clip_duration=_motion_seconds(
                options.get(CONF_INTERCOM_MOTION_CLIP_DURATION),
                INTERCOM_MOTION_CLIP_DURATION_RANGE,
                DEFAULT_INTERCOM_MOTION_CLIP_DURATION,
            ),
        )


def _motion_seconds(value: Any, limits: tuple[int, int], default: int) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        return default
    try:
        seconds = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    minimum, maximum = limits
    return seconds if minimum <= seconds <= maximum else default


def option_enabled(value: Any, default: bool) -> bool:
    """Return bool option value with tolerant coercion."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "on", "yes"}:
            return True
        if lowered in {"0", "false", "off", "no"}:
            return False
    return default
