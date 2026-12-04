"""Sensor platform for Loxone."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

try:
    from homeassistant.helpers import entity_registry as er
except ImportError:  # pragma: no cover - fallback for lightweight test stubs
    er = None  # type: ignore[assignment]
try:
    from homeassistant.const import MAX_LENGTH_STATE_STATE
except ImportError:  # pragma: no cover - fallback for test stubs
    MAX_LENGTH_STATE_STATE = 255

from .const import (
    AC_CONTROL_TYPES,
    ACCESS_DENIED_STATE_CANDIDATES,
    ACCESS_GRANTED_STATE_CANDIDATES,
    ACCESS_TYPE_HINTS,
    CLIMATE_AIR_QUALITY_STATE_CANDIDATES,
    CLIMATE_CO2_STATE_CANDIDATES,
    CLIMATE_CONTROL_TYPES,
    CLIMATE_CURRENT_TEMPERATURE_STATE_CANDIDATES,
    CLIMATE_HUMIDITY_STATE_CANDIDATES,
    CLIMATE_TARGET_TEMPERATURE_STATE_CANDIDATES,
    DOMAIN,
    HANDLED_CONTROL_TYPES,
    POWER_SUPPLY_CONTROL_TYPES,
    PRESENCE_ILLUMINANCE_STATE_CANDIDATES,
    PRESENCE_SOUND_STATE_CANDIDATES,
    SENSOR_CONTROL_TYPES,
    TRACKER_CONTROL_TYPES,
)
from .entity import (
    LoxoneEntity,
    coerce_bool,
    coerce_float,
    control_entity_unique_id,
    control_primary_state,
    first_matching_state_name,
    infer_unit,
    miniserver_device_info,
    normalize_state_name,
    state_is_boolean,
)
from .intercom import (
    intercom_history_state_name,
    is_intercom_control,
    is_intercom_system_schema_webpage,
)
from .intercom_media import (
    async_intercom_history_entries,
    coerce_intercom_datetime,
    intercom_last_bell_timestamp,
    supports_intercom_history,
)
from .models import LoxoneControl
from .runtime import entry_bridge

CAMEL_CASE_SPLIT_RE = re.compile(r"(?<!^)(?=[A-Z])")
ENERGY_UNITS = {"wh", "kwh", "mwh", "gwh", "j", "kj", "mj", "gj"}
POWER_UNITS = {"w", "kw", "mw", "gw"}
DURATION_UNITS = {"ms", "s", "min", "h", "d"}
POWER_SUPPLY_BATTERY_STATE_CANDIDATES = (
    "batteryLevel",
    "batteryStateOfCharge",
    "stateOfCharge",
    "chargeLevel",
    "batteryPercent",
)
POWER_SUPPLY_REMAINING_TIME_STATE_CANDIDATES = (
    "remainingTime",
    "timeRemaining",
    "supplyTimeRemaining",
    "remainingRuntime",
    "remainingDuration",
    "batteryRuntime",
)
METER_STATE_KIND_ACTUAL = "actual"
METER_STATE_KIND_TOTAL = "total"
METER_ACTUAL_STATE_CANDIDATES = (
    "actual",
    "act",
    "current",
    "currentValue",
    "power",
    "momentaryPower",
    "instantPower",
    "value",
)
METER_TOTAL_STATE_CANDIDATES = (
    "total",
    "sum",
    "counter",
    "energy",
    "consumption",
    "totalEnergy",
    "totalConsumption",
    "energyCounter",
    "consumptionCounter",
)
POWER_SUPPLY_KIND_BATTERY = "battery_level"
POWER_SUPPLY_KIND_REMAINING_TIME = "remaining_time"
LOXONE_TIME_EPOCH = datetime(2009, 1, 1, tzinfo=UTC)
UNIX_TIME_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
PRESENCE_KIND_ILLUMINANCE = "illuminance"
PRESENCE_KIND_SOUND_LEVEL = "sound_level"
CLIMATE_OVERRIDE_ENTRIES_STATE_CANDIDATES = ("overrideEntries",)
LOCK_STATE_CANDIDATES = ("jLocked", "isLocked")
UNIVERSAL_EVENT_STATE_CANDIDATES = (
    "events",
    "event",
    "eventLog",
    "eventHistory",
    "history",
)
ACCESS_INFO_STATE_CANDIDATES = (
    "codeDate",
    "historyDate",
    "keyPadAuthType",
    "lastCode",
    "lastId",
    "lastTag",
    "lastUser",
    "nfcLearnResult",
)
TIMESTAMP_STATE_CANDIDATES = (
    "codeDate",
    "historyDate",
    "lastBellTimestamp",
    "lastEventTimestamp",
    "eventTime",
    "timestamp",
)
SYSTEM_DIAGNOSTIC_METRICS = (
    {
        "key": "numtasks",
        "name": "System Tasks",
        "unit": None,
        "icon": "mdi:playlist-check",
        "integer": True,
        "state_class": SensorStateClass.MEASUREMENT,
    },
    {
        "key": "cpu",
        "name": "CPU Load",
        "unit": "%",
        "icon": "mdi:cpu-64-bit",
        "integer": False,
        "state_class": SensorStateClass.MEASUREMENT,
    },
    {
        "key": "heap",
        "name": "Memory Usage",
        "unit": "%",
        "icon": "mdi:memory",
        "integer": False,
        "state_class": SensorStateClass.MEASUREMENT,
    },
    {
        "key": "ints",
        "name": "System Interrupts",
        "unit": None,
        "icon": "mdi:pulse",
        "integer": True,
        "state_class": SensorStateClass.TOTAL_INCREASING,
    },
)

_DURATION_UNIT_ALIASES = {
    "msec": "ms",
    "millisecond": "ms",
    "milliseconds": "ms",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "mins": "min",
    "minute": "min",
    "minutes": "min",
    "hr": "h",
    "hrs": "h",
    "hour": "h",
    "hours": "h",
    "day": "d",
    "days": "d",
}
HUMIDITY_STATE_KEYS = {
    normalize_state_name(value) for value in CLIMATE_HUMIDITY_STATE_CANDIDATES
}
CO2_STATE_KEYS = {
    normalize_state_name(value) for value in CLIMATE_CO2_STATE_CANDIDATES
}
AIR_QUALITY_STATE_KEYS = {
    normalize_state_name(value) for value in CLIMATE_AIR_QUALITY_STATE_CANDIDATES
}
PRESENCE_ILLUMINANCE_STATE_KEYS = {
    normalize_state_name(value) for value in PRESENCE_ILLUMINANCE_STATE_CANDIDATES
}
PRESENCE_SOUND_STATE_KEYS = {
    normalize_state_name(value) for value in PRESENCE_SOUND_STATE_CANDIDATES
}
PRESENCE_BINARY_STATE_KEYS = {
    normalize_state_name(value)
    for value in (
        "active",
        "presence",
        "motion",
        "alarm",
        "value",
        "isActive",
        "enabled",
    )
}
PRESENCE_ILLUMINANCE_HINTS = ("illum", "bright", "lux", "lumi", "light")
PRESENCE_SOUND_HINTS = ("noise", "sound", "acoust", "loud", "db", "decibel")
CLIMATE_STATE_TRAILING_INDEX_RE = re.compile(r"[_\-\s]+\d+$")
CLIMATE_METADATA_STATE_HINTS = (
    "mode",
    "status",
    "fan",
    "capabil",
    "window",
    "lock",
    "override",
    "boundary",
    "info",
)
CLIMATE_TEMPERATURE_STATE_HINTS = ("temp", "temperature")
_AC_CONFIG_STATE_NAMES = {
    "airflows",
    "fanspeeds",
    "modelist",
    "modes",
    "operatingmodelist",
    "operatingmodes",
    "settings",
}
_AC_DIAGNOSTIC_STATE_NAMES = _AC_CONFIG_STATE_NAMES | {
    "defaultfan",
    "fan",
    "maxtemp",
    "mintemp",
    "mode",
    "operatingmode",
    "override",
    "pausereason",
    "pausetime",
    "pauseuntil",
    "silentmode",
    "status",
    "ventmode",
}
METER_ACTUAL_STATE_KEYS = {
    normalize_state_name(value) for value in METER_ACTUAL_STATE_CANDIDATES
}
METER_TOTAL_STATE_KEYS = {
    normalize_state_name(value) for value in METER_TOTAL_STATE_CANDIDATES
}
ACCESS_TYPE_HINT_KEYS = tuple(hint.casefold() for hint in ACCESS_TYPE_HINTS)
UNIVERSAL_EVENT_STATE_KEYS = {
    normalize_state_name(value) for value in UNIVERSAL_EVENT_STATE_CANDIDATES
}
ACCESS_INFO_STATE_KEYS = {
    normalize_state_name(value) for value in ACCESS_INFO_STATE_CANDIDATES
}
LOCK_STATE_KEYS = {
    normalize_state_name(value) for value in LOCK_STATE_CANDIDATES
}
J_LOCKED_STATE_KEY = normalize_state_name("jLocked")
TIMESTAMP_STATE_KEYS = {
    normalize_state_name(value) for value in TIMESTAMP_STATE_CANDIDATES
}
STATE_HISTORY_SEPARATOR = "|"
STATE_DETAIL_SEPARATOR = "\x14"
STATE_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f]+")


@dataclass(frozen=True, slots=True)
class _Reading:
    label: str
    unit: str | None = None
    device_class: str | None = None
    cumulative: bool = False


_PRIMARY_READINGS = {
    "Fronius": ("prodCurr", "consCurr", "gridCurr", "batteryCurr", "prodTotal"),
    "Heatmixer": ("tempTarget", "tempActual"),
    "Hourcounter": ("total",),
    "InfoOnlyAnalog": ("value",),
    "InfoOnlyText": ("text", "value"),
    "TextState": ("text", "value"),
}
_NUMERIC_READINGS = {
    "EnergyManager": {
        "currentPower": _Reading("Current power"),
        "currentBat": _Reading("Current battery input"),
    },
    "Fronius": {
        "prodCurr": _Reading("Production power", "kW", "POWER"),
        "consCurr": _Reading("Consumption power", "kW", "POWER"),
        "gridCurr": _Reading("Grid power", "kW", "POWER"),
        "batteryCurr": _Reading("Battery power", "kW", "POWER"),
        "stateOfCharge": _Reading("Battery level", "%", "BATTERY"),
        "prodCurrDay": _Reading("Production today", "kWh", "ENERGY", cumulative=True),
        "prodCurrMonth": _Reading("Production this month", "kWh", "ENERGY", cumulative=True),
        "prodCurrYear": _Reading("Production this year", "kWh", "ENERGY", cumulative=True),
        "prodTotal": _Reading("Production total", "kWh", "ENERGY", cumulative=True),
        "consCurrDay": _Reading("Consumption today", "kWh", "ENERGY", cumulative=True),
    },
    "Heatmixer": {
        "tempActual": _Reading("Actual temperature", None, "TEMPERATURE"),
        "tempTarget": _Reading("Target temperature", None, "TEMPERATURE"),
    },
    "Hourcounter": {
        "total": _Reading("Runtime", "s", "DURATION", cumulative=True),
        "remaining": _Reading("Maintenance remaining", "s", "DURATION"),
        "maintenanceInterval": _Reading("Maintenance interval", "s", "DURATION"),
        "overdueSince": _Reading("Maintenance overdue duration", "s", "DURATION"),
    },
    "PresenceDetector": {
        "time": _Reading("Overrun time", "s", "DURATION"),
    },
    "WindowMonitor": {
        "numOpen": _Reading("Open"),
        "numClosed": _Reading("Closed"),
        "numTilted": _Reading("Tilted"),
        "numOffline": _Reading("Offline"),
        "numLocked": _Reading("Locked"),
        "numUnlocked": _Reading("Unlocked"),
    },
    "EnergyManager2": {
        "Gpwr": _Reading("Grid power", "kW", "POWER"),
        "Spwr": _Reading("Storage power", "kW", "POWER"),
        "Ppwr": _Reading("Production power", "kW", "POWER"),
        "Ssoc": _Reading("Storage charge", "%", "BATTERY"),
        "MinSoc": _Reading("Minimum storage charge", "%"),
        "MaxSpwr": _Reading("Maximum storage power", "kW", "POWER"),
    },
    "PowerUnit": {
        "outputPower": _Reading("Output power", "kW", "POWER"),
        **{
            f"CP{output}": _Reading(f"Output {output} power", "kW", "POWER")
            for output in range(1, 8)
        },
    },
    "Ventilation": {
        "speed": _Reading("Ventilation speed", "%"),
        "humidityIndoor": _Reading("Indoor humidity", "%", "HUMIDITY"),
        "humidityMax": _Reading("Maximum humidity", "%", "HUMIDITY"),
        "airQualityIndoor": _Reading("Indoor air quality", "ppm"),
        "airQualityMax": _Reading("Maximum air quality", "ppm"),
        "temperatureIndoor": _Reading("Indoor temperature", None, "TEMPERATURE"),
        "temperatureOutdoor": _Reading("Outdoor temperature", None, "TEMPERATURE"),
        "temperatureTarget": _Reading("Target temperature", None, "TEMPERATURE"),
        "frostTemp": _Reading("Frost protection temperature", None, "TEMPERATURE"),
    },
}
_METER_EXTRA_READINGS = {
    "totalNeg": "Reverse total",
    "totalDay": "Total today",
    "totalWeek": "Total this week",
    "totalMonth": "Total this month",
    "totalYear": "Total this year",
    "totalNegDay": "Reverse total today",
    "totalNegWeek": "Reverse total this week",
    "totalNegMonth": "Reverse total this month",
    "totalNegYear": "Reverse total this year",
    "storage": "Storage",
}
_VENTILATION_LIMIT_READINGS = {
    "presenceMin": ("hasPresenceMin", "Minimum speed when present"),
    "presenceMax": ("hasPresenceMax", "Maximum speed when present"),
    "absenceMin": ("hasAbsenceMin", "Minimum speed when absent"),
    "absenceMax": ("hasAbsenceMax", "Maximum speed when absent"),
}
_VENTILATION_LIMIT_KEYS = frozenset(map(normalize_state_name, _VENTILATION_LIMIT_READINGS))
_TEXT_STATE_TYPES = {"InfoOnlyText", "TextState"}
_MONITOR_TYPES = {"EnergyFlowMonitor", "EnergyManager", "EnergyManager2", "Ventilation"}


def _finite_reading(value: Any) -> float | None:
    numeric = coerce_float(value)
    return numeric if numeric is not None and isfinite(numeric) else None


def _reading_unit(control: LoxoneControl, state_name: str, reading: _Reading) -> str | None:
    if reading.device_class == "TEMPERATURE":
        unit = infer_unit(control, state_name)
        return unit if unit in {"°C", "°F", "K"} else None
    return reading.unit


def _reading_device_class(reading: _Reading, unit: str | None) -> SensorDeviceClass | None:
    return getattr(SensorDeviceClass, reading.device_class) if reading.device_class and unit else None
EVENT_LOG_ATTRIBUTE_MAX_ENTRIES = 50


def _normalized_unit(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip().lower()


def _climate_state_key_candidates(state_name: str) -> tuple[str, ...]:
    normalized = normalize_state_name(state_name)
    stripped = CLIMATE_STATE_TRAILING_INDEX_RE.sub("", state_name)
    if stripped == state_name:
        return (normalized,)
    stripped_normalized = normalize_state_name(stripped)
    if stripped_normalized == normalized:
        return (normalized,)
    return (normalized, stripped_normalized)


def _state_name_matches_any_key(state_name: str, keys: set[str]) -> bool:
    return any(candidate in keys for candidate in _climate_state_key_candidates(state_name))


def _is_j_locked_state_name(state_name: str) -> bool:
    return normalize_state_name(state_name) == J_LOCKED_STATE_KEY


def _is_humidity_state_name(state_name: str) -> bool:
    return _state_name_matches_any_key(state_name, HUMIDITY_STATE_KEYS)


def _is_co2_state_name(state_name: str) -> bool:
    return _state_name_matches_any_key(state_name, CO2_STATE_KEYS)


def _is_air_quality_state_name(state_name: str) -> bool:
    return _state_name_matches_any_key(state_name, AIR_QUALITY_STATE_KEYS)


def _has_climate_state_trailing_index(state_name: str) -> bool:
    return CLIMATE_STATE_TRAILING_INDEX_RE.search(state_name) is not None


def _climate_metric_state_group_key(state_name: str) -> str | None:
    if _is_humidity_state_name(state_name):
        return "humidity"
    if _is_co2_state_name(state_name):
        return "co2"
    if _is_air_quality_state_name(state_name):
        return "air_quality"
    if _state_name_matches_any_key(state_name, {normalize_state_name("voc")}):
        return "voc"
    return None


def _select_climate_state_names(
    control: LoxoneControl, excluded_states: set[str]
) -> list[str]:
    ordered_state_names: list[str] = []
    latest_metric_state: dict[str, str] = {}
    metrics_with_indexed_states: set[str] = set()

    for state_name in control.states:
        if state_name in excluded_states or _is_j_locked_state_name(state_name):
            continue
        ordered_state_names.append(state_name)

        metric_key = _climate_metric_state_group_key(state_name)
        if metric_key is None:
            continue
        latest_metric_state[metric_key] = state_name
        if _has_climate_state_trailing_index(state_name):
            metrics_with_indexed_states.add(metric_key)

    selected_state_names: list[str] = []
    for state_name in ordered_state_names:
        metric_key = _climate_metric_state_group_key(state_name)
        if metric_key is None or metric_key not in metrics_with_indexed_states:
            selected_state_names.append(state_name)
            continue
        if latest_metric_state.get(metric_key) == state_name:
            selected_state_names.append(state_name)

    return selected_state_names


def _is_energy_unit(value: str | None) -> bool:
    normalized = _normalized_unit(value)
    return normalized in ENERGY_UNITS if normalized else False


def _is_power_unit(value: str | None) -> bool:
    normalized = _normalized_unit(value)
    return normalized in POWER_UNITS if normalized else False


def _is_duration_unit(value: str | None) -> bool:
    normalized = _normalized_unit(value)
    return normalized in DURATION_UNITS if normalized else False


def _normalize_duration_unit(value: str | None) -> str | None:
    normalized = _normalized_unit(value)
    if normalized is None:
        return None
    if normalized in DURATION_UNITS:
        return normalized
    return _DURATION_UNIT_ALIASES.get(normalized)


def _coerce_int(value: object) -> int | None:
    numeric = coerce_float(value)
    if numeric is None:
        return None
    return int(numeric)


def _truncate_state_text(value: str) -> str:
    cleaned = value.replace(STATE_DETAIL_SEPARATOR, " - ")
    cleaned = STATE_CONTROL_CHAR_RE.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split())

    if len(cleaned) <= MAX_LENGTH_STATE_STATE:
        return cleaned

    entries = [
        entry.strip()
        for entry in cleaned.split(STATE_HISTORY_SEPARATOR)
        if entry and entry.strip()
    ]
    candidate = entries[-1] if entries else cleaned

    if len(candidate) <= MAX_LENGTH_STATE_STATE:
        return candidate
    if MAX_LENGTH_STATE_STATE <= 3:
        return candidate[:MAX_LENGTH_STATE_STATE]
    return f"{candidate[: MAX_LENGTH_STATE_STATE - 3].rstrip()}..."


def _sensor_native_value(value: Any) -> Any:
    numeric = coerce_float(value)
    if numeric is not None:
        return numeric if isfinite(numeric) else None
    if isinstance(value, str):
        return _truncate_state_text(value)
    if isinstance(value, (Mapping, list, tuple, set)):
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except TypeError:
            encoded = str(value)
        return _truncate_state_text(encoded)
    return _truncate_state_text(str(value)) if value is not None else None


def _event_log_entries(
    value: Any,
    *,
    max_entries: int | None = EVENT_LOG_ATTRIBUTE_MAX_ENTRIES,
) -> list[str]:
    entries = _collect_event_log_entries(value)
    if max_entries is None:
        return entries
    return entries[:max_entries]


def _collect_event_log_entries(value: Any) -> list[str]:
    if value is None:
        return []

    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("{") or raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                return _split_event_log_text(raw)
            return _collect_event_log_entries(parsed)
        return _split_event_log_text(raw)

    if isinstance(value, Mapping):
        for key in (
            "entries",
            "events",
            "items",
            "history",
            "records",
            "log",
            "result",
            "value",
        ):
            nested = _mapping_get_case_insensitive(value, key)
            nested_entries = _collect_event_log_entries(nested)
            if nested_entries:
                return nested_entries
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except TypeError:
            encoded = str(value)
        encoded = encoded.strip()
        return [encoded] if encoded else []

    if isinstance(value, (list, tuple, set)):
        entries: list[str] = []
        for item in value:
            entries.extend(_collect_event_log_entries(item))
        return entries

    text = str(value).strip()
    return [text] if text else []


def _split_event_log_text(value: str) -> list[str]:
    cleaned = value.replace(STATE_DETAIL_SEPARATOR, " - ")
    cleaned = STATE_CONTROL_CHAR_RE.sub(" ", cleaned)
    cleaned = cleaned.strip()
    if not cleaned:
        return []

    entries = [
        " ".join(fragment.split())
        for fragment in re.split(r"[\r\n|]+", cleaned)
        if fragment and fragment.strip()
    ]
    return entries or [" ".join(cleaned.split())]


def _coerce_override_entries(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, str):
        raw = value.strip()
        if raw:
            try:
                decoded = json.loads(raw)
            except (TypeError, ValueError):
                decoded = None
            if isinstance(decoded, Mapping):
                return [dict(decoded)]
            if isinstance(decoded, list):
                return [dict(entry) for entry in decoded if isinstance(entry, Mapping)]
    if isinstance(value, Mapping):
        return [dict(value)]
    if isinstance(value, list):
        return [dict(entry) for entry in value if isinstance(entry, Mapping)]
    return []


def _is_override_entries_state_name(state_name: str) -> bool:
    normalized = normalize_state_name(state_name)
    return "override" in normalized and ("entries" in normalized or "entry" in normalized)


def _find_climate_override_entries_state(control: LoxoneControl) -> str | None:
    state_name = first_matching_state_name(control, CLIMATE_OVERRIDE_ENTRIES_STATE_CANDIDATES)
    if state_name is not None:
        return state_name

    for candidate in control.states:
        if _is_override_entries_state_name(candidate):
            return candidate
    return None


def _find_power_supply_battery_state(control: LoxoneControl) -> str | None:
    state_name = first_matching_state_name(
        control,
        POWER_SUPPLY_BATTERY_STATE_CANDIDATES,
    )
    if state_name is not None:
        return state_name

    for state_name in control.states:
        normalized = normalize_state_name(state_name)
        if "battery" in normalized and "level" in normalized:
            return state_name
        if "charge" in normalized and "level" in normalized:
            return state_name
        if "state" in normalized and "charge" in normalized:
            return state_name
    return None


def _find_power_supply_remaining_time_state(control: LoxoneControl) -> str | None:
    state_name = first_matching_state_name(
        control,
        POWER_SUPPLY_REMAINING_TIME_STATE_CANDIDATES,
    )
    if state_name is not None:
        return state_name

    for state_name in control.states:
        normalized = normalize_state_name(state_name)
        if "remaining" in normalized and "time" in normalized:
            return state_name
        if "time" in normalized and "left" in normalized:
            return state_name
        if "runtime" in normalized:
            return state_name
    return None


def _meter_state_kind_from_name(state_name: str) -> str:
    normalized = normalize_state_name(state_name)
    if normalized in METER_TOTAL_STATE_KEYS:
        return METER_STATE_KIND_TOTAL
    return METER_STATE_KIND_ACTUAL


def _score_meter_total_state(normalized_state_name: str) -> int:
    score = 0
    if normalized_state_name in METER_TOTAL_STATE_KEYS:
        score += 100
    if "total" in normalized_state_name:
        score += 50
    if "energy" in normalized_state_name:
        score += 40
    if "consumption" in normalized_state_name:
        score += 30
    if "counter" in normalized_state_name:
        score += 20
    if "current" in normalized_state_name or "actual" in normalized_state_name:
        score -= 35
    if "power" in normalized_state_name:
        score -= 25
    if any(
        period in normalized_state_name
        for period in (
            "day",
            "daily",
            "week",
            "weekly",
            "month",
            "monthly",
            "year",
            "yearly",
            "today",
            "yesterday",
        )
    ):
        score -= 20
    return score


def _score_meter_actual_state(normalized_state_name: str) -> int:
    score = 0
    if normalized_state_name in METER_ACTUAL_STATE_KEYS:
        score += 100
    if "actual" in normalized_state_name:
        score += 45
    if "current" in normalized_state_name:
        score += 40
    if "power" in normalized_state_name:
        score += 35
    if "instant" in normalized_state_name or "moment" in normalized_state_name:
        score += 25
    if "total" in normalized_state_name:
        score -= 45
    if "consumption" in normalized_state_name or "energy" in normalized_state_name:
        score -= 25
    return score


def _pick_best_meter_state(
    control: LoxoneControl,
    score_fn,
    excluded: set[str] | None = None,
) -> str | None:
    excluded = excluded or set()
    best_state: str | None = None
    best_score = 0
    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or state_is_boolean(control, state_name)
        ):
            continue
        score = score_fn(normalize_state_name(state_name))
        if score > best_score:
            best_score = score
            best_state = state_name
    return best_state


def _find_meter_total_state(
    control: LoxoneControl, excluded: set[str] | None = None
) -> str | None:
    excluded = (excluded or set()) | {
        state_name
        for state_name in control.states
        if normalize_state_name(state_name) in METER_ACTUAL_STATE_KEYS
    }
    state_name = first_matching_state_name(control, METER_TOTAL_STATE_CANDIDATES)
    if state_name is not None and not state_is_boolean(control, state_name):
        return state_name

    scored_state = _pick_best_meter_state(control, _score_meter_total_state, excluded)
    if scored_state is not None:
        return scored_state

    for candidate in control.states:
        if candidate in excluded or _is_j_locked_state_name(candidate) or state_is_boolean(control, candidate):
            continue
        unit = infer_unit(control, candidate) or infer_unit(control, METER_STATE_KIND_TOTAL)
        if _is_energy_unit(unit):
            return candidate
    return None


def _is_presence_detector_control(control: LoxoneControl) -> bool:
    return normalize_state_name(control.type).startswith(
        normalize_state_name("PresenceDetector")
    )


def _is_presence_illuminance_state_name(state_name: str) -> bool:
    normalized = normalize_state_name(state_name)
    if normalized in PRESENCE_ILLUMINANCE_STATE_KEYS:
        return True
    return any(fragment in normalized for fragment in PRESENCE_ILLUMINANCE_HINTS)


def _is_presence_sound_state_name(state_name: str) -> bool:
    normalized = normalize_state_name(state_name)
    if normalized in PRESENCE_SOUND_STATE_KEYS:
        return True
    return any(fragment in normalized for fragment in PRESENCE_SOUND_HINTS)


def _find_presence_illuminance_state(
    control: LoxoneControl, excluded: set[str] | None = None
) -> str | None:
    excluded = excluded or set()

    state_name = first_matching_state_name(control, PRESENCE_ILLUMINANCE_STATE_CANDIDATES)
    if (
        state_name is not None
        and state_name not in excluded
        and normalize_state_name(state_name) not in PRESENCE_BINARY_STATE_KEYS
    ):
        return state_name

    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or normalize_state_name(state_name) in PRESENCE_BINARY_STATE_KEYS
        ):
            continue
        if _is_presence_illuminance_state_name(state_name):
            return state_name

    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or normalize_state_name(state_name) in PRESENCE_BINARY_STATE_KEYS
        ):
            continue
        unit = _normalized_unit(infer_unit(control, state_name))
        if unit in {"lx", "lux"}:
            return state_name
    return None


def _find_presence_sound_state(
    control: LoxoneControl, excluded: set[str] | None = None
) -> str | None:
    excluded = excluded or set()

    state_name = first_matching_state_name(control, PRESENCE_SOUND_STATE_CANDIDATES)
    if (
        state_name is not None
        and state_name not in excluded
        and normalize_state_name(state_name) not in PRESENCE_BINARY_STATE_KEYS
    ):
        return state_name

    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or normalize_state_name(state_name) in PRESENCE_BINARY_STATE_KEYS
        ):
            continue
        if _is_presence_sound_state_name(state_name):
            return state_name

    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or normalize_state_name(state_name) in PRESENCE_BINARY_STATE_KEYS
        ):
            continue
        unit = _normalized_unit(infer_unit(control, state_name))
        if unit in {"db", "db(a)", "dba"}:
            return state_name
    return None


def _build_presence_detector_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    illuminance_state = _find_presence_illuminance_state(control)
    excluded_states = {state_name for state_name in (illuminance_state,) if state_name}
    sound_state = _find_presence_sound_state(control, excluded=excluded_states)

    entities: list[SensorEntity] = []
    if illuminance_state is not None:
        entities.append(
            LoxonePresenceAnalogSensor(
                bridge,
                control,
                illuminance_state,
                "Illuminance",
                PRESENCE_KIND_ILLUMINANCE,
            )
        )
    if sound_state is not None:
        entities.append(
            LoxonePresenceAnalogSensor(
                bridge,
                control,
                sound_state,
                "Sound Level",
                PRESENCE_KIND_SOUND_LEVEL,
            )
        )
    entities.extend(_build_numeric_readings(bridge, control, _NUMERIC_READINGS["PresenceDetector"]))
    if (state_name := first_matching_state_name(control, ("activeSince",))) is not None:
        entities.append(
            LoxoneTimestampStateSensor(bridge, control, state_name, "Active since", LOXONE_TIME_EPOCH)
        )
    return entities


def _find_meter_actual_state(control: LoxoneControl, excluded: set[str] | None = None) -> str | None:
    excluded = excluded or set()

    state_name = first_matching_state_name(control, METER_ACTUAL_STATE_CANDIDATES)
    if state_name is not None and state_name not in excluded and not state_is_boolean(control, state_name):
        return state_name

    scored_state = _pick_best_meter_state(
        control,
        _score_meter_actual_state,
        excluded=excluded,
    )
    if scored_state is not None:
        return scored_state

    for candidate in control.states:
        if (
            candidate in excluded
            or _is_j_locked_state_name(candidate)
            or state_is_boolean(control, candidate)
        ):
            continue
        return candidate
    return None


def _build_meter_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    extra_names = {
        raw_name: state_name
        for raw_name in _METER_EXTRA_READINGS
        if (state_name := first_matching_state_name(control, (raw_name,))) is not None
    }
    excluded_states = set(extra_names.values())
    total_state = _find_meter_total_state(control, excluded_states)
    if total_state is not None:
        excluded_states.add(total_state)
    actual_state = _find_meter_actual_state(control, excluded=excluded_states)

    entities: list[SensorEntity] = []
    if actual_state is not None:
        entities.append(
            LoxoneMeterSensor(
                bridge,
                control,
                actual_state,
                METER_STATE_KIND_ACTUAL,
            )
        )
    if total_state is not None and total_state != actual_state:
        entities.append(
            LoxoneMeterSensor(
                bridge,
                control,
                total_state,
                METER_STATE_KIND_TOTAL,
            )
        )

    used_uuids = {
        control.state_uuid(state_name)
        for state_name in (actual_state, total_state)
        if state_name is not None
    }
    for raw_name, state_name in extra_names.items():
        state_uuid = control.state_uuid(state_name)
        if state_uuid in used_uuids:
            continue
        used_uuids.add(state_uuid)
        unit = infer_unit(control, raw_name)
        is_storage = raw_name == "storage"
        device_class = None
        if _is_energy_unit(unit):
            device_class = "ENERGY_STORAGE" if is_storage else "ENERGY"
        entities.append(
            LoxoneNumericStateSensor(
                bridge,
                control,
                state_name,
                _Reading(_METER_EXTRA_READINGS[raw_name], unit, device_class, cumulative=not is_storage),
            )
        )
    return entities


def _matching_universal_event_states(control: LoxoneControl) -> list[str]:
    event_states: list[str] = []
    for state_name in control.states:
        if _is_j_locked_state_name(state_name) or state_is_boolean(control, state_name):
            continue
        if normalize_state_name(state_name) in UNIVERSAL_EVENT_STATE_KEYS:
            event_states.append(state_name)
    return event_states


def _build_universal_event_sensors(
    bridge,
    control: LoxoneControl,
) -> tuple[list[SensorEntity], set[str]]:
    entities: list[SensorEntity] = []
    covered_state_names: set[str] = set()
    for state_name in _matching_universal_event_states(control):
        entities.append(LoxoneEventStateSensor(bridge, control, state_name))
        covered_state_names.add(state_name)
    return entities, covered_state_names


def _build_tracker_sensors(
    bridge,
    control: LoxoneControl,
    excluded_state_names: set[str] | None = None,
) -> list[SensorEntity]:
    excluded = excluded_state_names or set()
    entities: list[SensorEntity] = []
    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or state_is_boolean(control, state_name)
        ):
            continue
        entities.append(LoxoneEventStateSensor(bridge, control, state_name))

    if entities:
        return entities

    for state_name in control.states:
        if state_name in excluded or _is_j_locked_state_name(state_name):
            continue
        return [LoxoneNamedStateSensor(bridge, control, state_name)]

    return []


def _is_access_like_control(control: LoxoneControl) -> bool:
    normalized_type = control.type.casefold()
    normalized_name = control.name.casefold()
    if any(hint in normalized_type or hint in normalized_name for hint in ACCESS_TYPE_HINT_KEYS):
        return True

    if (
        first_matching_state_name(control, ACCESS_GRANTED_STATE_CANDIDATES) is not None
        and first_matching_state_name(control, ACCESS_DENIED_STATE_CANDIDATES) is not None
    ):
        return True

    return any(
        normalize_state_name(state_name) in ACCESS_INFO_STATE_KEYS
        for state_name in control.states
    )


def _build_access_state_sensors(
    bridge,
    control: LoxoneControl,
    excluded_state_names: set[str] | None = None,
) -> list["LoxoneAccessStateSensor"]:
    if not _is_access_like_control(control):
        return []

    excluded = excluded_state_names or set()
    entities: list[LoxoneAccessStateSensor] = []
    for state_name in control.states:
        if (
            state_name in excluded
            or _is_j_locked_state_name(state_name)
            or state_is_boolean(control, state_name)
        ):
            continue
        if normalize_state_name(state_name) in LOCK_STATE_KEYS:
            continue
        entities.append(LoxoneAccessStateSensor(bridge, control, state_name))
    return entities


def _first_non_boolean_state_name(
    control: LoxoneControl,
    excluded_state_names: set[str] | None = None,
) -> str | None:
    excluded = excluded_state_names or set()
    for state_name in control.states:
        if state_name in excluded or _is_j_locked_state_name(state_name):
            continue
        if state_is_boolean(control, state_name):
            continue
        return state_name
    return None


def _build_intercom_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    entities: list[SensorEntity] = []
    history_state_name = intercom_history_state_name(control)
    if supports_intercom_history(bridge, control):
        entities.append(LoxoneIntercomHistorySensor(bridge, control, history_state_name))
    device_state_name = first_matching_state_name(control, ("deviceState",))
    if device_state_name is not None:
        entities.append(LoxoneIntercomDeviceStatusSensor(bridge, control, device_state_name))
    return entities


def _build_power_supply_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    battery_state = _find_power_supply_battery_state(control)
    remaining_time_state = _find_power_supply_remaining_time_state(control)

    entities: list[SensorEntity] = []
    if battery_state is not None:
        entities.append(
            LoxonePowerSupplySensor(
                bridge,
                control,
                battery_state,
                "Battery level",
                POWER_SUPPLY_KIND_BATTERY,
            )
        )

    if remaining_time_state is not None and remaining_time_state != battery_state:
        if control.type == "PowerUnit" and normalize_state_name(remaining_time_state) == "supplytimeremaining":
            entities.append(
                LoxoneTimestampStateSensor(
                    bridge, control, remaining_time_state, "Remaining time", UNIX_TIME_EPOCH
                )
            )
        else:
            entities.append(
                LoxonePowerSupplySensor(
                    bridge,
                    control,
                    remaining_time_state,
                    "Remaining time",
                    POWER_SUPPLY_KIND_REMAINING_TIME,
                )
            )

    if control.type == "PowerUnit":
        entities.extend(_build_numeric_readings(bridge, control, _NUMERIC_READINGS["PowerUnit"]))
        entities.extend(
            _build_diagnostic_sensors(
                bridge,
                control,
                {
                    name
                    for name in control.states
                    if normalize_state_name(name) not in {"fuse", "deviceinfo"}
                },
            )
        )
        return entities

    if entities:
        return entities

    fallback_state = _first_non_boolean_state_name(control)
    if fallback_state is None:
        return []
    return [
        LoxonePowerSupplySensor(
            bridge,
            control,
            fallback_state,
            fallback_state,
            "",
        )
    ]


def _build_diagnostic_sensors(
    bridge,
    control: LoxoneControl,
    excluded_state_names: set[str] | None = None,
) -> list[SensorEntity]:
    excluded = excluded_state_names or set()
    return [
        LoxoneDiagnosticSensor(bridge, control, state_name)
        for state_name in control.states
        if (
            state_name not in excluded
            and not _is_j_locked_state_name(state_name)
            and not state_is_boolean(control, state_name)
        )
    ]


def _build_control_sensor_entities(bridge, control: LoxoneControl) -> list[SensorEntity]:
    if control.type == "Webpage":
        return [
            LoxoneWebpageSensor(
                bridge,
                control,
                enabled_default=not is_intercom_system_schema_webpage(
                    control,
                    bridge.controls_by_action,
                ),
            )
        ]

    if is_intercom_control(control):
        return _build_intercom_sensors(bridge, control)

    entities, covered_state_names = _build_universal_event_sensors(bridge, control)

    if control.type in {"Meter", "Wallbox2"}:
        entities.extend(_build_meter_sensors(bridge, control))
        return entities

    if control.type in POWER_SUPPLY_CONTROL_TYPES:
        entities.extend(_build_power_supply_sensors(bridge, control))
        return entities

    if control.type in CLIMATE_CONTROL_TYPES:
        entities.extend(_build_climate_state_sensors(bridge, control))
        return entities

    if _is_presence_detector_control(control):
        entities.extend(_build_presence_detector_sensors(bridge, control))
        return entities

    if control.type in TRACKER_CONTROL_TYPES:
        entities.extend(
            _build_tracker_sensors(
                bridge,
                control,
                excluded_state_names=covered_state_names,
            )
        )
        return entities

    if control.type in SENSOR_CONTROL_TYPES or control.type == "InfoOnlyText":
        primary = LoxonePrimarySensor(bridge, control)
        entities.append(primary)
        entities.extend(
            _build_numeric_readings(
                bridge,
                control,
                _NUMERIC_READINGS.get(control.type, {}),
                excluded_uuids=set(primary.relevant_state_uuids()),
            )
        )
        return entities

    if control.type in _MONITOR_TYPES:
        readings = (
            _energy_flow_readings(control)
            if control.type == "EnergyFlowMonitor"
            else _NUMERIC_READINGS[control.type]
        )
        entities.extend(
            _build_numeric_readings(bridge, control, readings, preserve_state_ids=True)
        )
        if control.type == "Ventilation":
            entities.extend(_build_ventilation_sensors(bridge, control))
        watched = {uuid for entity in entities for uuid in entity.relevant_state_uuids()}
        entities.extend(
            _build_diagnostic_sensors(
                bridge,
                control,
                {
                    name
                    for name, uuid in control.states.items()
                    if uuid in watched
                    or (
                        control.type == "Ventilation"
                        and normalize_state_name(name) in _VENTILATION_LIMIT_KEYS
                    )
                },
            )
        )
        return entities

    if control.type in HANDLED_CONTROL_TYPES:
        return entities

    access_entities = _build_access_state_sensors(
        bridge,
        control,
        excluded_state_names=covered_state_names,
    )
    if access_entities:
        entities.extend(access_entities)
        return entities

    entities.extend(
        _build_diagnostic_sensors(
            bridge,
            control,
            excluded_state_names=covered_state_names,
        )
    )
    return entities


def _build_numeric_readings(
    bridge,
    control: LoxoneControl,
    readings: Mapping[str, _Reading],
    *,
    excluded_uuids: set[str] | None = None,
    preserve_state_ids: bool = False,
) -> list[SensorEntity]:
    used = set(excluded_uuids or ())
    entities: list[SensorEntity] = []
    for raw_name, reading in readings.items():
        state_name = first_matching_state_name(control, (raw_name,))
        if state_name is None:
            continue
        state_uuid = control.state_uuid(state_name)
        if state_uuid is None or state_uuid in used:
            continue
        used.add(state_uuid)
        entities.append(
            LoxoneNumericStateSensor(
                bridge, control, state_name, reading, preserve_state_id=preserve_state_ids
            )
        )
    return entities


def _build_ventilation_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    entities: list[SensorEntity] = []
    if (state_name := first_matching_state_name(control, ("overwriteUntil",))) is not None:
        entities.append(
            LoxoneTimestampStateSensor(
                bridge, control, state_name, "Override ends", UNIX_TIME_EPOCH, preserve_state_id=True
            )
        )
    entities.extend(
        _build_numeric_readings(
            bridge,
            control,
            {
                name: _Reading(label, "%")
                for name, (lock, label) in _VENTILATION_LIMIT_READINGS.items()
                if coerce_bool(_mapping_get_case_insensitive(control.details, lock)) is True
            },
            preserve_state_ids=True,
        )
    )
    return entities


def _energy_flow_readings(control: LoxoneControl) -> dict[str, _Reading]:
    unit = infer_unit(control, "actual")
    power_class = "POWER" if _is_power_unit(unit) else None
    readings = {
        "Ppwr": _Reading("Production power", unit, power_class),
        "Gpwr": _Reading("Grid power", unit, power_class),
        "Spwr": _Reading("Storage power", unit, power_class),
        "Pre": _Reading("Export price"),
        "Pri": _Reading("Import price"),
        "CO2": _Reading("Carbon intensity", "kg/kWh"),
    }
    nodes = control.details.get("nodes")
    if not isinstance(nodes, list):
        return readings
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        state_name = node.get("actualEfmState")
        if not isinstance(state_name, str) or not state_name:
            continue
        title = node.get("title")
        label = title.strip() if isinstance(title, str) and title.strip() else state_name
        readings.setdefault(state_name, _Reading(label, unit, power_class))
    return readings


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    bridge = entry_bridge(entry)
    entities: list[SensorEntity] = []
    if _supports_miniserver_system_diagnostics(bridge):
        entities.extend(_build_miniserver_system_sensors(bridge))

    for control in bridge.controls:
        entities.extend(_build_control_sensor_entities(bridge, control))

    _restore_tracker_entries_entities(hass, entities)
    async_add_entities(entities)


def _restore_tracker_entries_entities(
    hass: HomeAssistant,
    entities: list[SensorEntity],
) -> None:
    """Re-enable tracker entries sensors disabled by older default behavior."""
    if er is None:
        return

    registry_get = getattr(er, "async_get", None)
    if not callable(registry_get):
        return
    registry = registry_get(hass)
    if not all(
        hasattr(registry, attr)
        for attr in ("async_get_entity_id", "async_get", "async_update_entity")
    ):
        return

    integration_disabled_flag = getattr(
        getattr(er, "RegistryEntryDisabler", object),
        "INTEGRATION",
        "integration",
    )

    normalized_entries = normalize_state_name("entries")
    for entity in entities:
        if not isinstance(entity, LoxoneEventStateSensor):
            continue
        if entity.control.type not in TRACKER_CONTROL_TYPES:
            continue
        if normalize_state_name(getattr(entity, "_state_name", "")) != normalized_entries:
            continue

        unique_id = getattr(entity, "unique_id", None) or getattr(
            entity, "_attr_unique_id", None
        )
        if not isinstance(unique_id, str) or not unique_id:
            continue

        entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
        if entity_id is None:
            continue
        registry_entry = registry.async_get(entity_id)
        if registry_entry is None:
            continue

        disabled_by = getattr(registry_entry, "disabled_by", None)
        if disabled_by not in (integration_disabled_flag, "integration"):
            continue
        registry.async_update_entity(entity_id, disabled_by=None)


def _supports_miniserver_system_diagnostics(bridge) -> bool:
    return (
        callable(getattr(bridge, "system_stat_state_uuid", None))
        and callable(getattr(bridge, "system_stat_value", None))
        and callable(getattr(bridge, "system_stat_command", None))
    )


def _build_miniserver_system_sensors(bridge) -> list[SensorEntity]:
    return [
        LoxoneMiniserverSystemSensor(
            bridge=bridge,
            metric_key=spec["key"],
            name_suffix=spec["name"],
            native_unit=spec["unit"],
            icon=spec["icon"],
            integer_value=spec["integer"],
            state_class=spec["state_class"],
        )
        for spec in SYSTEM_DIAGNOSTIC_METRICS
    ]


def _build_climate_state_sensors(bridge, control: LoxoneControl) -> list[SensorEntity]:
    current_temp_state = first_matching_state_name(
        control, CLIMATE_CURRENT_TEMPERATURE_STATE_CANDIDATES
    )
    target_temp_state = first_matching_state_name(
        control, CLIMATE_TARGET_TEMPERATURE_STATE_CANDIDATES
    )
    override_entries_state = _find_climate_override_entries_state(control)
    lock_state = first_matching_state_name(control, LOCK_STATE_CANDIDATES)
    excluded_states = {
        state_name
        for state_name in (
            current_temp_state,
            target_temp_state,
            override_entries_state,
            lock_state,
        )
        if state_name
    }

    entities: list[SensorEntity] = []
    if override_entries_state is not None:
        entities.append(
            LoxoneClimateOverrideEntriesSensor(bridge, control, override_entries_state)
        )

    used_suffixes: set[str] = set()
    for state_name in _select_climate_state_names(control, excluded_states):
        suffix = _climate_state_suffix(state_name)
        unique_suffix = suffix
        if unique_suffix in used_suffixes:
            unique_suffix = f"{suffix} {state_name}"
        used_suffixes.add(unique_suffix)
        entities.append(
            LoxoneClimateStateSensor(
                bridge,
                control,
                state_name,
                unique_suffix,
            )
        )
    return entities


def _climate_state_suffix(state_name: str) -> str:
    if _is_humidity_state_name(state_name):
        return "Humidity"
    if _is_co2_state_name(state_name):
        return "CO2"
    if _is_air_quality_state_name(state_name):
        return "Air Quality"

    humanized = CAMEL_CASE_SPLIT_RE.sub(" ", state_name)
    humanized = humanized.replace("_", " ").replace("-", " ").strip()
    if not humanized:
        return state_name
    return humanized[0].upper() + humanized[1:]


def _is_climate_metadata_state_name(state_name: str) -> bool:
    normalized = normalize_state_name(state_name)
    return any(fragment in normalized for fragment in CLIMATE_METADATA_STATE_HINTS)


def _is_likely_climate_temperature_state_name(state_name: str) -> bool:
    normalized = normalize_state_name(state_name)
    if not any(fragment in normalized for fragment in CLIMATE_TEMPERATURE_STATE_HINTS):
        return False
    return not _is_climate_metadata_state_name(state_name)


def _measurement_state_class(value: Any) -> SensorStateClass | None:
    return SensorStateClass.MEASUREMENT if _finite_reading(value) is not None else None


class LoxoneSingleStateSensor(LoxoneEntity, SensorEntity):
    """Base sensor entity bound to one Loxone state."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        suffix: str | None = None,
    ) -> None:
        super().__init__(bridge, control, state_name if suffix is None else suffix)
        self._state_name = state_name

    def relevant_state_uuids(self):
        state_uuid = self.control.state_uuid(self._state_name)
        return [state_uuid] if state_uuid else []


class LoxoneNumericStateSensor(LoxoneSingleStateSensor):
    """Numeric state whose meaning is defined by the control protocol."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        reading: _Reading,
        *,
        preserve_state_id: bool = False,
    ) -> None:
        super().__init__(bridge, control, state_name, reading.label)
        if preserve_state_id:
            self._attr_unique_id = control_entity_unique_id(
                bridge.serial, control.uuid_action, state_name
            )
        unit = _reading_unit(control, state_name, reading)
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = _reading_device_class(reading, unit)
        self._attr_state_class = (
            SensorStateClass.TOTAL_INCREASING if reading.cumulative else SensorStateClass.MEASUREMENT
        )

    @property
    def native_value(self) -> float | None:
        return _finite_reading(self.state_value(self._state_name))


class LoxoneTimestampStateSensor(LoxoneSingleStateSensor):
    """UTC timestamp with the epoch defined by the Loxone state."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        label: str,
        epoch: datetime,
        *,
        preserve_state_id: bool = False,
    ) -> None:
        super().__init__(bridge, control, state_name, label)
        if preserve_state_id:
            self._attr_unique_id = control_entity_unique_id(
                bridge.serial, control.uuid_action, state_name
            )
        self._attr_device_class = SensorDeviceClass.TIMESTAMP
        self._epoch = epoch

    @property
    def native_value(self) -> datetime | None:
        value = _finite_reading(self.state_value(self._state_name))
        if value is None or value <= 0:
            return None
        try:
            return self._epoch + timedelta(seconds=value)
        except OverflowError:
            return None


class LoxonePrimarySensor(LoxoneEntity, SensorEntity):
    """Primary read-only sensor for one Loxone control."""

    def __init__(self, bridge, control: LoxoneControl) -> None:
        super().__init__(bridge, control)
        self._state_name = first_matching_state_name(control, _PRIMARY_READINGS.get(control.type, ()))
        if self._state_name is None:
            self._state_name, _ = control_primary_state(control)
        if control.type == "InfoOnlyText" and self._state_name is not None:
            self._attr_unique_id = control_entity_unique_id(
                bridge.serial, control.uuid_action, self._state_name
            )
        state_key = normalize_state_name(self._state_name or "")
        self._reading = next(
            (
                reading
                for state_name, reading in _NUMERIC_READINGS.get(control.type, {}).items()
                if normalize_state_name(state_name) == state_key
            ),
            None,
        )

    def relevant_state_uuids(self):
        state_uuid = self.control.state_uuid(self._state_name) if self._state_name else None
        return [state_uuid] if state_uuid else []

    @property
    def native_value(self) -> Any:
        if self._state_name is None:
            return None
        value = self.state_value(self._state_name)
        if self.control.type in _TEXT_STATE_TYPES:
            return _truncate_state_text(str(value)) if value is not None else None
        if self._reading is not None or self.control.type == "InfoOnlyAnalog":
            return _finite_reading(value)
        return _sensor_native_value(value)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self._state_name is None or self.control.type in _TEXT_STATE_TYPES:
            return None
        if self._reading is not None:
            return _reading_unit(self.control, self._state_name, self._reading)
        return infer_unit(self.control, self._state_name)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        unit = self.native_unit_of_measurement
        if self._reading is not None:
            return _reading_device_class(self._reading, unit)
        if _is_energy_unit(unit) and not self._is_instantaneous:
            return SensorDeviceClass.ENERGY
        if _is_power_unit(unit):
            return SensorDeviceClass.POWER
        if unit in {"°C", "°F", "K"}:
            return SensorDeviceClass.TEMPERATURE
        if unit == "lx":
            return SensorDeviceClass.ILLUMINANCE
        return None

    @property
    def _is_instantaneous(self) -> bool:
        if self._state_name is None:
            return False
        normalized = normalize_state_name(self._state_name)
        return any(
            fragment in normalized
            for fragment in ("actual", "current", "power", "instant", "moment")
        )

    @property
    def state_class(self) -> SensorStateClass | None:
        if self._reading is not None:
            return (
                SensorStateClass.TOTAL_INCREASING
                if self._reading.cumulative
                else SensorStateClass.MEASUREMENT
            )
        unit = self.native_unit_of_measurement
        if _is_energy_unit(unit) and not self._is_instantaneous:
            return SensorStateClass.TOTAL_INCREASING
        if _is_energy_unit(unit) or _is_power_unit(unit) or unit in {"°C", "°F", "K", "lx"}:
            return SensorStateClass.MEASUREMENT
        return None


class LoxoneMiniserverSystemSensor(SensorEntity):
    """Hub-level Miniserver diagnostics sensor from `dev/sys/*` commands."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        bridge,
        metric_key: str,
        name_suffix: str,
        native_unit: str | None,
        icon: str,
        integer_value: bool,
        state_class: SensorStateClass | None,
    ) -> None:
        self.bridge = bridge
        self._metric_key = metric_key
        self._state_uuid = bridge.system_stat_state_uuid(metric_key)
        self._native_unit = native_unit
        self._integer_value = integer_value
        self._state_class = state_class
        self._remove_listener = None
        self._attr_name = name_suffix
        self._attr_unique_id = f"{bridge.serial}-system-{metric_key}"
        self._attr_icon = icon

    @property
    def available(self) -> bool:
        return self.bridge.available

    @property
    def device_info(self):
        return miniserver_device_info(self.bridge)

    async def async_added_to_hass(self) -> None:
        self._remove_listener = self.bridge.add_listener(
            self._handle_bridge_update,
            [self._state_uuid],
        )

    async def async_will_remove_from_hass(self) -> None:
        if self._remove_listener:
            self._remove_listener()
            self._remove_listener = None

    def _handle_bridge_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int | float | None:
        value = self.bridge.system_stat_value(self._metric_key)
        numeric = coerce_float(value)
        if numeric is None:
            return None
        if self._integer_value:
            return int(numeric)
        return numeric

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self._native_unit

    @property
    def state_class(self) -> SensorStateClass | None:
        return self._state_class

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "metric_key": self._metric_key,
        }
        command = self.bridge.system_stat_command(self._metric_key)
        if command:
            attrs["webservice_command"] = command
        return attrs


class LoxoneMeterSensor(LoxoneSingleStateSensor):
    """Specialized meter sensor."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        meter_kind: str | None = None,
    ) -> None:
        self._meter_kind = meter_kind or _meter_state_kind_from_name(state_name)
        entity_suffix = self._meter_kind if meter_kind is not None else state_name
        super().__init__(bridge, control, state_name, entity_suffix)

    @property
    def native_value(self) -> float | None:
        return _finite_reading(self.state_value(self._state_name))

    @property
    def native_unit_of_measurement(self) -> str | None:
        unit = (
            infer_unit(self.control, self._meter_kind)
            if self._meter_kind in {METER_STATE_KIND_ACTUAL, METER_STATE_KIND_TOTAL}
            else None
        )
        return unit or infer_unit(self.control, self._state_name)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        unit = self.native_unit_of_measurement
        if self._meter_kind == METER_STATE_KIND_TOTAL:
            return SensorDeviceClass.ENERGY if _is_energy_unit(unit) else None
        if _is_power_unit(unit):
            return SensorDeviceClass.POWER
        if unit in {"m³/h", "L/min", "L/s", "L/h"}:
            return SensorDeviceClass.VOLUME_FLOW_RATE
        return None

    @property
    def state_class(self) -> SensorStateClass | None:
        return (
            SensorStateClass.TOTAL_INCREASING
            if self._meter_kind == METER_STATE_KIND_TOTAL
            else SensorStateClass.MEASUREMENT
        )


class LoxonePowerSupplySensor(LoxoneSingleStateSensor):
    """PowerSupply-related sensor."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        suffix: str,
        kind: str,
    ) -> None:
        super().__init__(bridge, control, state_name, suffix)
        self._kind = kind

    @property
    def native_value(self) -> Any:
        return _sensor_native_value(self.state_value(self._state_name))

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self._kind == POWER_SUPPLY_KIND_BATTERY:
            return "%"

        unit = infer_unit(self.control, self._state_name)
        if self._kind == POWER_SUPPLY_KIND_REMAINING_TIME:
            return _normalize_duration_unit(unit) or unit
        return unit

    @property
    def device_class(self) -> SensorDeviceClass | None:
        if self._kind == POWER_SUPPLY_KIND_BATTERY:
            return SensorDeviceClass.BATTERY

        if self._kind == POWER_SUPPLY_KIND_REMAINING_TIME:
            return (
                SensorDeviceClass.DURATION
                if _is_duration_unit(self.native_unit_of_measurement)
                else None
            )
        return None

    @property
    def state_class(self) -> SensorStateClass | None:
        return _measurement_state_class(self.state_value(self._state_name))


class LoxonePresenceAnalogSensor(LoxoneSingleStateSensor):
    """Illuminance and sound-level sensors for PresenceDetector controls."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        suffix: str,
        kind: str,
    ) -> None:
        super().__init__(bridge, control, state_name, suffix)
        self._kind = kind
        if self._kind == PRESENCE_KIND_ILLUMINANCE:
            self._attr_icon = "mdi:brightness-6"
        elif self._kind == PRESENCE_KIND_SOUND_LEVEL:
            self._attr_icon = "mdi:volume-high"

    @property
    def native_value(self) -> Any:
        return _sensor_native_value(self.state_value(self._state_name))

    @property
    def native_unit_of_measurement(self) -> str | None:
        unit = infer_unit(self.control, self._state_name)
        normalized_unit = _normalized_unit(unit)

        if self._kind == PRESENCE_KIND_ILLUMINANCE:
            if normalized_unit in {"db", "db(a)", "dba"}:
                return "lx"
            if normalized_unit == "lux":
                return "lx"
            return unit or "lx"

        if self._kind == PRESENCE_KIND_SOUND_LEVEL:
            if normalized_unit in {"lx", "lux"}:
                return "dB"
            return unit or "dB"

        return unit

    @property
    def device_class(self) -> SensorDeviceClass | None:
        if self._kind == PRESENCE_KIND_ILLUMINANCE:
            return getattr(SensorDeviceClass, "ILLUMINANCE", None)

        if self._kind == PRESENCE_KIND_SOUND_LEVEL:
            return getattr(
                SensorDeviceClass,
                "SOUND_PRESSURE",
                getattr(SensorDeviceClass, "SOUND_LEVEL", None),
            )
        return None

    @property
    def state_class(self) -> SensorStateClass | None:
        return _measurement_state_class(self.state_value(self._state_name))

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        attrs["presence_sensor_state"] = self._state_name
        attrs["presence_sensor_kind"] = self._kind
        return attrs


class LoxoneClimateOverrideEntriesSensor(LoxoneSingleStateSensor):
    """Count and expose active climate override entries."""

    _attr_icon = "mdi:playlist-edit"

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
    ) -> None:
        super().__init__(bridge, control, state_name, "Override Entries")

    @property
    def native_value(self) -> int:
        entries = _coerce_override_entries(self.state_value(self._state_name))
        return len(entries)

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        entries = _coerce_override_entries(self.state_value(self._state_name))
        attrs["override_entries_state"] = self._state_name
        attrs["override_active"] = bool(entries)
        attrs["override_entries"] = entries

        reason_codes: list[int] = []
        sources: list[str] = []
        for entry in entries:
            reason = _coerce_int(entry.get("reason"))
            if reason is not None and reason not in reason_codes:
                reason_codes.append(reason)

            source = entry.get("source")
            if isinstance(source, str):
                source = source.strip()
                if source and source not in sources:
                    sources.append(source)

        if reason_codes:
            attrs["override_reason_codes"] = reason_codes
        if sources:
            attrs["override_sources"] = sources
        return attrs


class LoxoneClimateStateSensor(LoxoneSingleStateSensor):
    """Additional sensor for climate-related states beyond temperature."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        state_name: str,
        suffix: str,
    ) -> None:
        super().__init__(bridge, control, state_name, suffix)
        if control.type in AC_CONTROL_TYPES:
            state_key = normalize_state_name(state_name)
            if state_key in _AC_DIAGNOSTIC_STATE_NAMES:
                self._attr_entity_category = EntityCategory.DIAGNOSTIC
            if state_key in _AC_CONFIG_STATE_NAMES:
                self._attr_entity_registry_visible_default = False

    @property
    def native_value(self) -> Any:
        value = self.state_value(self._state_name)
        if _is_override_entries_state_name(self._state_name):
            return len(_coerce_override_entries(value))
        return _sensor_native_value(value)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if _is_override_entries_state_name(self._state_name):
            return None
        if _is_climate_metadata_state_name(self._state_name):
            return None
        if _is_humidity_state_name(self._state_name):
            return "%"
        if _is_co2_state_name(self._state_name):
            return "ppm"

        unit = infer_unit(self.control, self._state_name)
        if unit is None:
            return None
        if "°" in unit and not _is_likely_climate_temperature_state_name(self._state_name):
            return None
        return unit

    @property
    def device_class(self) -> SensorDeviceClass | None:
        if _is_humidity_state_name(self._state_name):
            return getattr(SensorDeviceClass, "HUMIDITY", None)
        if _is_co2_state_name(self._state_name):
            return getattr(SensorDeviceClass, "CO2", None)
        if _state_name_matches_any_key(self._state_name, {normalize_state_name("voc")}):
            return getattr(SensorDeviceClass, "VOLATILE_ORGANIC_COMPOUNDS", None)
        if _is_air_quality_state_name(self._state_name):
            return getattr(SensorDeviceClass, "AQI", None)
        return None

    @property
    def state_class(self) -> SensorStateClass | None:
        if coerce_float(self.state_value(self._state_name)) is None:
            return None

        if _is_humidity_state_name(self._state_name):
            return SensorStateClass.MEASUREMENT
        if _is_co2_state_name(self._state_name):
            return SensorStateClass.MEASUREMENT
        if _is_air_quality_state_name(self._state_name):
            return SensorStateClass.MEASUREMENT
        if _state_name_matches_any_key(self._state_name, {normalize_state_name("voc")}):
            return SensorStateClass.MEASUREMENT
        if _is_climate_metadata_state_name(self._state_name):
            return None
        if self.native_unit_of_measurement is None:
            return None
        return SensorStateClass.MEASUREMENT


class LoxoneIntercomDeviceStatusSensor(LoxoneEntity, SensorEntity):
    """Represent the status reported by the Intercom device."""

    _attr_device_class = getattr(SensorDeviceClass, "ENUM", None)
    _attr_options = ["unknown", "online", "rebooting", "initializing"]
    _attr_icon = "mdi:doorbell-video"

    def __init__(self, bridge, control: LoxoneControl, state_name: str) -> None:
        super().__init__(bridge, control, "Device Status")
        self._set_intercom_entity_name("sensor", "intercom_device_status")
        self._state_name = state_name

    def relevant_state_uuids(self) -> tuple[str, ...]:
        return (self.control.states[self._state_name],)

    @property
    def native_value(self) -> str | None:
        status = coerce_float(self.state_value(self._state_name))
        if status is None or not status.is_integer() or not 0 <= status < len(self._attr_options):
            return None
        return self._attr_options[int(status)]


class LoxoneIntercomHistorySensor(LoxoneEntity, SensorEntity):
    """Intercom history sensor with latest bell event metadata."""

    _attr_icon = "mdi:image-multiple"
    _attr_device_class = getattr(SensorDeviceClass, "TIMESTAMP", None)

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        history_state_name: str | None,
    ) -> None:
        super().__init__(bridge, control, "History")
        self._set_intercom_entity_name("sensor", "intercom_history")
        self._history_state_name = history_state_name
        self._latest_event_time: datetime | None = None
        self._event_count = 0
        self._history_timestamps: list[str] = []

    @property
    def should_poll(self) -> bool:
        return True

    def relevant_state_uuids(self):
        uuids: list[str] = []
        for state_name in self.control.states:
            if state_name is None:
                continue
            state_uuid = self.control.state_uuid(state_name)
            if state_uuid and state_uuid not in uuids:
                uuids.append(state_uuid)
        return uuids

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self.async_update()

    def _handle_bridge_update(self) -> None:
        self.async_schedule_update_ha_state(True)

    async def async_update(self) -> None:
        history_entries = await async_intercom_history_entries(
            self.bridge,
            self.control,
            state_value_getter=self.state_value,
        )

        self._history_timestamps = [
            entry.raw_timestamp
            for entry in history_entries
            if entry.event_time is not None
        ]
        self._event_count = len(history_entries)

        latest_entry = next(iter(history_entries), None)
        self._latest_event_time = (
            latest_entry.event_time if latest_entry is not None else None
        )

        if self._latest_event_time is None:
            self._latest_event_time = intercom_last_bell_timestamp(
                self.control,
                state_value_getter=self.state_value,
            )
        if self._latest_event_time is None:
            self._latest_event_time = self._timestamp_fallback_value()

    @property
    def native_value(self) -> datetime | None:
        return self._latest_event_time

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        if self._history_state_name is not None:
            attrs["history_state"] = self._history_state_name
        attrs["event_count"] = self._event_count
        if self._history_timestamps:
            attrs["history_timestamps"] = self._history_timestamps
        return attrs

    def _timestamp_fallback_value(self) -> datetime | None:
        for state_name in self.control.states:
            raw_value = self.state_value(state_name)
            timestamp = _timestamp_state_value(state_name, raw_value)
            if timestamp is not None:
                return timestamp
            timestamp = coerce_intercom_datetime(raw_value)
            if timestamp is not None and normalize_state_name(state_name).endswith("date"):
                return timestamp
        return None


class LoxoneNamedStateSensor(LoxoneSingleStateSensor):
    """Read-only sensor exposing one selected control state."""

    def __init__(self, bridge, control: LoxoneControl, state_name: str) -> None:
        super().__init__(bridge, control, state_name)

    @property
    def native_value(self) -> Any:
        value = self.state_value(self._state_name)
        timestamp_value = _timestamp_state_value(self._state_name, value)
        if timestamp_value is not None:
            return timestamp_value
        if _is_override_entries_state_name(self._state_name):
            return len(_coerce_override_entries(value))
        return _sensor_native_value(value)

    @property
    def native_unit_of_measurement(self) -> str | None:
        value = self.state_value(self._state_name)
        if _timestamp_state_value(self._state_name, value) is not None:
            return None
        if _is_override_entries_state_name(self._state_name):
            return None
        return infer_unit(self.control, self._state_name)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        value = self.state_value(self._state_name)
        if _timestamp_state_value(self._state_name, value) is not None:
            return getattr(SensorDeviceClass, "TIMESTAMP", None)
        return None

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        attrs["state_name"] = self._state_name
        return attrs


class LoxoneEventStateSensor(LoxoneNamedStateSensor):
    """Always-on event/history sensor created for universal event states."""

    _attr_icon = "mdi:history"
    _attr_force_update = True

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        attrs["event_state"] = self._state_name
        log_entries = _event_log_entries(
            self.state_value(self._state_name),
            max_entries=None,
        )
        if log_entries:
            attrs["log_entry_count"] = len(log_entries)
            attrs["latest_log_entry"] = log_entries[-1]
            attrs["log_entries"] = log_entries[-EVENT_LOG_ATTRIBUTE_MAX_ENTRIES:]
        return attrs


class LoxoneAccessStateSensor(LoxoneNamedStateSensor):
    """Always-on access sensor exposing last-code/user/tag style states."""

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        attrs["access_state"] = self._state_name
        return attrs


class LoxoneDiagnosticSensor(LoxoneNamedStateSensor):
    """Disabled-by-default raw state sensor for unsupported control types."""

    _attr_entity_registry_enabled_default = False


class LoxoneWebpageSensor(LoxoneEntity, SensorEntity):
    """Read-only sensor exposing Webpage control target URL."""

    def __init__(
        self,
        bridge,
        control: LoxoneControl,
        enabled_default: bool = True,
    ) -> None:
        super().__init__(bridge, control)
        self._attr_entity_registry_enabled_default = enabled_default

    @property
    def native_value(self) -> Any:
        url = self.control.details.get("url")
        return _truncate_state_text(str(url).strip()) if url is not None else None


def _timestamp_state_value(state_name: str, value: Any) -> datetime | None:
    normalized = normalize_state_name(state_name)
    if normalized not in TIMESTAMP_STATE_KEYS and not normalized.endswith("timestamp"):
        return None
    return coerce_intercom_datetime(value)


def _mapping_get_case_insensitive(mapping: Mapping[str, Any], key: str) -> Any:
    if key in mapping:
        return mapping[key]

    wanted = normalize_state_name(key)
    for current_key, value in mapping.items():
        if isinstance(current_key, str) and normalize_state_name(current_key) == wanted:
            return value
    return None
