"""Bind optional motion recording to the Miniserver config entry lifecycle."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from homeassistant.core import callback

from .options import IntercomMotionOptions

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .bridge import LoxoneBridge
    from .intercom_motion import IntercomMotionMonitor

_LOGGER = logging.getLogger(__name__)


@callback
def async_prepare_intercom_motion(
    hass: HomeAssistant, entry: ConfigEntry, bridge: LoxoneBridge
) -> dict[str, IntercomMotionMonitor]:
    """Prepare monitor and storage objects before the platforms add entities."""
    options = IntercomMotionOptions.from_options(entry.options)
    if not options.enabled:
        return {}

    from .camera import intercom_webrtc_available, local_intercom_device_uuid

    devices = {
        control.uuid_action: device_uuid
        for control in bridge.controls
        if (device_uuid := local_intercom_device_uuid(control)) is not None
    }
    if not devices or not intercom_webrtc_available(bridge):
        _LOGGER.warning(
            "Intercom motion recording requires local WebRTC for an Intercom Gen 2."
        )
        return {}

    media_dirs = hass.config.media_dirs
    media_dir = media_dirs.get("local") or next(iter(media_dirs.values()), None)
    if not media_dir:
        _LOGGER.warning("Intercom motion recording requires a Home Assistant media directory.")
        return {}

    from .intercom_motion import IntercomMotionMonitor
    from .intercom_recordings import IntercomRecordings
    from .intercom_webrtc_camera import IntercomRtcLoader

    loader = IntercomRtcLoader(hass)
    return {
        control_id: IntercomMotionMonitor(
            hass,
            bridge,
            device_uuid,
            IntercomRecordings(media_dir, entry.entry_id, control_id),
            loader,
            options,
        )
        for control_id, device_uuid in devices.items()
    }


@callback
def async_start_intercom_motion(
    hass: HomeAssistant, entry: ConfigEntry, bridge: LoxoneBridge
) -> None:
    """Start Home Assistant-owned tasks for configured cameras."""
    tasks = bridge.intercom_motion_tasks = []
    for control_id, monitor in bridge.intercom_motion.items():
        tasks.append(
            entry.async_create_background_task(
                hass, monitor.async_run(), f"loxone_intercom_motion_{control_id}"
            )
        )


async def async_stop_intercom_motion(bridge: LoxoneBridge) -> None:
    """Finish watcher cleanup before the Miniserver connection is shut down."""
    tasks = getattr(bridge, "intercom_motion_tasks", ())
    if tasks:
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
