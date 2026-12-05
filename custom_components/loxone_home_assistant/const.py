"""Constants for the Loxone integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.components.cover import DOMAIN as COVER_DOMAIN
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.text import DOMAIN as TEXT_DOMAIN
from homeassistant.const import Platform

DOMAIN = "loxone_home_assistant"
INTEGRATION_TITLE = "Loxone"

PLATFORMS: list[Platform | str] = [
    "alarm_control_panel",
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    getattr(Platform, "CAMERA", "camera"),
    Platform.CLIMATE,
    Platform.COVER,
    Platform.LIGHT,
    getattr(Platform, "MEDIA_PLAYER", "media_player"),
    Platform.NUMBER,
    "remote",
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]

DEFAULT_PORT = 443
DEFAULT_SCAN_TIMEOUT = 8
DEFAULT_KEEPALIVE_SECONDS = 240
DEFAULT_VERIFY_SSL = False
APP_PERMISSION = 4
WEB_PERMISSION = 2
CLIENT_INFO = "Loxone"

CONF_SERIAL = "serial"
CONF_CLIENT_UUID = "client_uuid"
CONF_TOKEN = "token"
CONF_TOKEN_VALID_UNTIL = "token_valid_until"
CONF_LOXAPP_VERSION = "loxapp_version"
CONF_SOFTWARE_VERSION = "software_version"
CONF_SERVER_MODEL = "server_model"
CONF_USE_TLS = "use_tls"
CONF_INTERCOM_USERNAME = "intercom_username"
CONF_INTERCOM_PASSWORD = "intercom_password"
CONF_INTERCOM_LANGUAGE = "intercom_language"
CONF_INTERCOM_MOTION_RECORDING = "intercom_motion_recording"
CONF_INTERCOM_MOTION_SENSITIVITY = "intercom_motion_sensitivity"
CONF_INTERCOM_MOTION_HOLD = "intercom_motion_hold"
CONF_INTERCOM_MOTION_CLIP_DURATION = "intercom_motion_clip_duration"
INTERCOM_LANGUAGES = {"auto": "Home Assistant", "pl": "Polski", "en": "English", "de": "Deutsch"}
CONF_ENABLE_LIGHT_MOOD_SELECT = "enable_light_mood_select"
CONF_EXPOSE_CONTROLLER_CHILD_LIGHTS = "expose_controller_child_lights"
CONF_USE_LOXONE_ICONS = "use_loxone_icons"

DEFAULT_ENABLE_LIGHT_MOOD_SELECT = True
DEFAULT_EXPOSE_CONTROLLER_CHILD_LIGHTS = True
DEFAULT_USE_LOXONE_ICONS = False
DEFAULT_INTERCOM_MOTION_RECORDING = False
DEFAULT_INTERCOM_MOTION_SENSITIVITY = "normal"
DEFAULT_INTERCOM_MOTION_HOLD = 5
DEFAULT_INTERCOM_MOTION_CLIP_DURATION = 30
INTERCOM_MOTION_SENSITIVITIES = ("low", "normal", "high")
INTERCOM_MOTION_HOLD_RANGE = (1, 15)
INTERCOM_MOTION_CLIP_DURATION_RANGE = (15, 60)


SERVICE_SEND_COMMAND = "send_command"
SERVICE_SEND_RAW_COMMAND = "send_raw_command"
SERVICE_SEND_TTS = "send_tts"
SERVICE_CALL_INTERCOM_FUNCTION = "call_intercom_function"
SERVICE_CALL_INTERCOM_COMMAND = "call_intercom_command"

SERVICE_ATTR_ENTRY_ID = "entry_id"
SERVICE_ATTR_UUID_ACTION = "uuid_action"
SERVICE_ATTR_COMMAND = "command"
SERVICE_ATTR_MESSAGE = "message"
SERVICE_ATTR_VOLUME = "volume"
SERVICE_ATTR_FUNCTION = "function"
SERVICE_ATTR_ARGUMENTS = "arguments"

LIGHT_CONTROL_TYPES = {
    "ColorPicker",
    "ColorPickerV2",
    "Dimmer",
    "LightController",
    "LightControllerV2",
    "LightsceneRGB",
}
SWITCH_CONTROL_TYPES = {"Switch", "TimedSwitch", "Alarm", "CarCharger", "Remote"}
BUTTON_CONTROL_TYPES = {
    "Pushbutton",
    "PushButton",
    "Push Button",
    "pushbutton",
    "push button",
}
COVER_CONTROL_TYPES = {"Jalousie", "Window", "Gate", "UpDownLeftRight"}
# Some Miniserver structure files use the AcControl spelling.
AC_CONTROL_TYPES = {"ACControl", "AcControl"}
CLIMATE_CONTROL_TYPES = {
    "IRoomController",
    "IRoomControllerV2",
    "RoomController",
    "RoomControllerV2",
    "PoolController",
    "Sauna",
    *AC_CONTROL_TYPES,
}
SENSOR_CONTROL_TYPES = {
    "AlarmClock",
    "Daytimer",
    "Fronius",
    "Heatmixer",
    "Hourcounter",
    "IRCV2Daytimer",
    "InfoOnlyAnalog",
    "Meter",
    "TextState",
    "Webpage",
    "WindowMonitor",
}
TRACKER_CONTROL_TYPES = {"Tracker"}
BINARY_SENSOR_CONTROL_TYPES = {"Alarm", "InfoOnlyDigital", "PresenceDetector", "SmokeAlarm"}
POWER_SUPPLY_CONTROL_TYPES = {"PowerSupply", "PowerSupplyV2", "PowerUnit"}
NUMBER_CONTROL_TYPES = {"Slider", "UpDownLeftRight", "ValueSelector"}
TEXT_CONTROL_TYPES = {"TextInput"}
MEDIA_PLAYER_CONTROL_TYPES = {"AudioZone", "AudioZoneV2", "CentralAudioZone"}
RADIO_SELECT_CONTROL_TYPES = {"Radio"}
INTERCOM_CONTROL_TYPES = {
    "Intercom",
    "IntercomV2",
    "DoorController",
    "DoorControllerV2",
    "DoorStation",
    "DoorStationV2",
}
INTERCOM_CAMERA_CONTROL_TYPES = INTERCOM_CONTROL_TYPES

DOORBELL_STATE_CANDIDATES = (
    "bell",
    "doorbell",
    "ring",
    "ringing",
    "isRinging",
    "call",
)
INTERCOM_PROXIMITY_STATE_CANDIDATES = (
    "proximity",
    "distance",
    "isNear",
    "near",
    "approach",
    "approaching",
    "personDetected",
    "person",
    "motion",
    "presence",
)
INTERCOM_CALL_STATE_CANDIDATES = (
    "call",
    "callActive",
    "isInCall",
    "incomingCall",
    "activeCall",
    "talking",
    "isTalking",
    "conversation",
    "voiceSession",
)
INTERCOM_LIGHT_STATE_CANDIDATES = (
    "light",
    "lightOn",
    "illumination",
    "backlight",
    "led",
    "ledOn",
    "flash",
    "floodlight",
)
INTERCOM_HISTORY_STATE_CANDIDATES = (
    "lastBellEvents",
    "lastBellTimestamp",
    "lastEventTimestamp",
)
PRESENCE_ILLUMINANCE_STATE_CANDIDATES = (
    "illuminance",
    "illumination",
    "brightness",
    "lightLevel",
    "lux",
    "luminosity",
    "ambientLight",
)
PRESENCE_SOUND_STATE_CANDIDATES = (
    "noise",
    "noiseLevel",
    "sound",
    "soundLevel",
    "acoustic",
    "acousticLevel",
    "loudness",
    "db",
)
INTERCOM_SYSTEM_SCHEMA_NAME_HINTS = (
    "system schema",
    "systemschemat",
    "schemat systemu",
    "schema",
    "schemat",
    "topology",
    "topologia",
)

ACCESS_TYPE_HINTS = (
    "access",
    "codetouch",
    "keypad",
    "nfc",
    "intercom",
)

ACCESS_GRANTED_STATE_CANDIDATES = (
    "access",
    "accessGranted",
    "granted",
    "success",
    "codeOk",
    "correctCode",
    "validCode",
    "grantedPulse",
)

ACCESS_DENIED_STATE_CANDIDATES = (
    "accessDenied",
    "denied",
    "wrongCode",
    "invalidCode",
    "accessError",
    "codeError",
    "failed",
    "failure",
)

CLIMATE_CURRENT_TEMPERATURE_STATE_CANDIDATES = (
    "tempActual",
    "temperature",
    "actualTemperature",
    "currentTemperature",
)
CLIMATE_TARGET_TEMPERATURE_STATE_CANDIDATES = (
    "tempTarget",
    "comfortTemperature",
    "setpoint",
    "targetTemperature",
    "desiredTemperature",
)
CLIMATE_HUMIDITY_STATE_CANDIDATES = (
    "humidity",
    "humidityActual",
    "actualHumidity",
    "humActual",
)
CLIMATE_CO2_STATE_CANDIDATES = (
    "co2",
    "co2Actual",
    "airCo2",
    "airCO2",
    "carbonDioxide",
)
CLIMATE_AIR_QUALITY_STATE_CANDIDATES = (
    "airQuality",
    "airQualityIndex",
    "iaq",
    "voc",
)

HANDLED_CONTROL_TYPES = (
    LIGHT_CONTROL_TYPES
    | SWITCH_CONTROL_TYPES
    | BUTTON_CONTROL_TYPES
    | COVER_CONTROL_TYPES
    | CLIMATE_CONTROL_TYPES
    | SENSOR_CONTROL_TYPES
    | TRACKER_CONTROL_TYPES
    | BINARY_SENSOR_CONTROL_TYPES
    | POWER_SUPPLY_CONTROL_TYPES
    | NUMBER_CONTROL_TYPES
    | TEXT_CONTROL_TYPES
    | MEDIA_PLAYER_CONTROL_TYPES
    | RADIO_SELECT_CONTROL_TYPES
    | INTERCOM_CONTROL_TYPES
)

EVENT_INTERCOM = f"{DOMAIN}_intercom_event"
EVENT_ACCESS = f"{DOMAIN}_access_event"

BOOLEAN_STATE_NAMES = {
    "active",
    "alarm",
    "bell",
    "charging",
    "connected",
    "enabled",
    "hasMail",
    "isAutomatic",
    "isCharging",
    "isLocked",
    "isSecured",
    "motion",
    "presence",
    "sunAutomation",
}

PRIMARY_STATE_CANDIDATES = (
    "active",
    "value",
    "position",
    "tempTarget",
    "tempActual",
    "text",
    "actual",
    "total",
)

STATE_NAME_UNITS = {
    "batteryLevel": "%",
    "batteryStateOfCharge": "%",
    "chargeLevel": "%",
    "humidity": "%",
    "humidityActual": "%",
    "actualHumidity": "%",
    "humActual": "%",
    "co2": "ppm",
    "co2Actual": "ppm",
    "airCo2": "ppm",
    "airCO2": "ppm",
    "carbonDioxide": "ppm",
    "position": "%",
    "stateOfCharge": "%",
    "tempActual": "°C",
    "tempTarget": "°C",
}

PLATFORM_DOMAINS = {
    BINARY_SENSOR_DOMAIN,
    BUTTON_DOMAIN,
    "camera",
    CLIMATE_DOMAIN,
    COVER_DOMAIN,
    LIGHT_DOMAIN,
    NUMBER_DOMAIN,
    SELECT_DOMAIN,
    SENSOR_DOMAIN,
    SWITCH_DOMAIN,
    TEXT_DOMAIN,
    "media_player",
}

MANUFACTURER = "Loxone"
