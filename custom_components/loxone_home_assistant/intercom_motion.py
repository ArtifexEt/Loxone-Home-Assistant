"""Detect motion and record silent clips from a local Intercom video track."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from fractions import Fraction
from importlib import import_module
from statistics import median
import logging
from typing import TYPE_CHECKING, Any

from .intercom_peer import IntercomPeer, IntercomPeerError, _jpeg_from_frame
from .intercom_recordings import IntercomRecordings

if TYPE_CHECKING:
    from .options import IntercomMotionOptions

_LOGGER = logging.getLogger(__name__)
_RETRY_DELAY = 15
_FRAME_TIMEOUT = 6
_MOTION_SAMPLE_INTERVAL = 1 / 8
_RECORDING_FRAME_RATE = 16
_MOTION_WIDTH = 96
_MOTION_HEIGHT = 54
_MIN_PIXEL_CHANGE = 24
_MIN_EXPOSURE_CHANGE = 8
_LUMA_BAND_WIDTH = 16
_MIN_LUMA_BAND_SAMPLES = 16
_CHANGED_AREA = {"low": 0.06, "normal": 0.03, "high": 0.015}
_TIMESTAMP_BASE = Fraction(1, 1000)
_RECORDING_RETRY_DELAY = 30
_PRUNE_INTERVAL = 60 * 60
_SNAPSHOT_INTERVAL = 10


class IntercomMotionMonitor:
    """Own a background video peer and publish motion while video is available."""

    def __init__(
        self,
        hass,
        bridge,
        device_uuid: str,
        recordings: IntercomRecordings,
        loader,
        options: IntercomMotionOptions,
    ) -> None:
        self._hass = hass
        self._bridge = bridge
        self._recordings = recordings
        self._options = options
        self.device_uuid = device_uuid
        self.loader = loader
        self._listeners: set[Callable[[], None]] = set()
        self._frame: Any = None
        self._prune_at = 0.0
        self._image_lock = asyncio.Lock()
        self._image: bytes | None = None
        self._image_size: tuple[int | None, int | None] | None = None
        self._image_at = -float("inf")
        self.video_source: tuple[IntercomPeer, Any] | None = None
        self.available = False
        self.is_on = False

    def async_subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Subscribe to changes in motion or availability on the HA event loop."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    async def async_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Reuse a current video frame for the camera preview."""
        async with self._image_lock:
            frame = self._frame
            if frame is None:
                return self._image
            now = asyncio.get_running_loop().time()
            if (width, height) != self._image_size or now - self._image_at >= _SNAPSHOT_INTERVAL:
                self._image_at = now
                self._image_size = (width, height)
                try:
                    self._image = await self._hass.async_add_executor_job(
                        _jpeg_from_frame, frame, width, height
                    )
                except Exception as error:
                    _LOGGER.debug("Could not render an Intercom snapshot (%s).", type(error).__name__)
            return self._image

    async def async_run(self) -> None:
        """Reconnect when the Intercom stops supplying frames."""
        loop = asyncio.get_running_loop()
        while True:
            try:
                await self._async_prune_if_due(loop.time())
                _, media, _ = await self.loader.async_load()
                av = await self._hass.async_add_executor_job(import_module, "av")
                await self._async_capture(media, av)
            except Exception as error:
                _LOGGER.debug("Intercom motion video disconnected (%s).", type(error).__name__)
            await asyncio.sleep(_RETRY_DELAY)

    async def _async_capture(self, media, av) -> None:
        capture = _MotionCapture(self._recordings, av, self._options)
        loop = asyncio.get_running_loop()
        sample_at = 0.0
        peer = await IntercomPeer.async_connect(self._bridge, self.device_uuid)
        track = None
        try:
            relay = media.MediaRelay()
            track = relay.subscribe(peer.video_track, buffered=False)
            self.video_source = (peer, relay)
            while True:
                async with asyncio.timeout(_FRAME_TIMEOUT):
                    frame = await track.recv()
                if frame is None:
                    raise IntercomPeerError("The Intercom did not provide a video frame.")
                now = loop.time()
                detect_motion = now >= sample_at
                if detect_motion or self.is_on:
                    motion, preview = await self._async_capture_job(
                        capture.process, frame, now, detect_motion
                    )
                    if detect_motion:
                        sample_at = now + _MOTION_SAMPLE_INTERVAL
                        self._frame = preview
                        self._update_state(True, motion)
                if now >= self._prune_at:
                    await self._async_prune_if_due(now)
        finally:
            self.video_source = None
            self._frame = None
            try:
                self._update_state(False, False)
                await self._async_capture_job(capture.finish)
            finally:
                if track is not None:
                    track.stop()
                await peer.async_close()

    async def _async_prune_if_due(self, now: float) -> None:
        if now < self._prune_at:
            return
        self._prune_at = now + _PRUNE_INTERVAL
        try:
            await self._hass.async_add_executor_job(self._recordings.prune)
        except OSError as error:
            _LOGGER.debug("Could not prune Intercom recordings (%s).", type(error).__name__)

    async def _async_capture_job(self, job: Callable, *args):
        future = self._hass.async_add_executor_job(job, *args)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            # Wait for the worker before closing its MP4 during unload.
            await asyncio.gather(future, return_exceptions=True)
            raise

    def _update_state(self, available: bool, is_on: bool) -> None:
        if (self.available, self.is_on) != (available, is_on):
            self.available, self.is_on = available, is_on
            for listener in tuple(self._listeners):
                listener()


class _MotionCapture:
    """Process sampled frames and manage one clip at a time in the executor."""

    def __init__(self, recordings: IntercomRecordings, av, options: IntercomMotionOptions) -> None:
        self._recordings = recordings
        self._av = av
        self._min_changed_pixels = round(_MOTION_WIDTH * _MOTION_HEIGHT * _CHANGED_AREA[options.sensitivity])
        self._hold_seconds = options.hold_seconds
        self._clip_duration = options.clip_duration
        self._previous: bytes | None = None
        self._previous_changed = False
        self._hold_until = 0.0
        self._clip: _Clip | None = None
        self._retry_at = 0.0

    def process(self, frame, now: float, detect_motion: bool = True) -> tuple[bool, Any]:
        """Analyze a detection sample or record a frame between samples."""
        preview = None
        if detect_motion:
            preview = _copy_video_frame(self._av, frame)
            self._detect_motion(preview, now)
        motion = now < self._hold_until
        if now >= self._retry_at:
            self._record_frame(frame, preview, now, motion)
        return motion, preview

    def _detect_motion(self, frame, now: float) -> None:
        luma = _grayscale(frame)
        changed = self._previous is not None and _scene_changed(
            self._previous, luma, self._min_changed_pixels
        )
        if changed and self._previous_changed:
            self._hold_until = now + self._hold_seconds
        self._previous, self._previous_changed = luma, changed

    def _record_frame(self, frame, preview, now: float, motion: bool) -> None:
        try:
            if self._clip is not None and (
                not motion or now - self._clip.started >= self._clip_duration
            ):
                self._publish_clip()
            if motion:
                if self._clip is None:
                    self._clip = _Clip(self._recordings, self._av, frame, now)
                self._clip.write(frame, preview, now)
        except (OSError, ValueError, RuntimeError, self._av.FFmpegError) as error:
            self._retry_at = now + _RECORDING_RETRY_DELAY
            self._discard_clip()
            _LOGGER.warning("Could not save an Intercom motion clip (%s).", type(error).__name__)

    def finish(self) -> None:
        """Finalize a partially recorded clip when the source stops."""
        try:
            self._publish_clip()
        except (OSError, ValueError, RuntimeError, self._av.FFmpegError) as error:
            _LOGGER.warning("Could not finalize an Intercom motion clip (%s).", type(error).__name__)

    def _publish_clip(self) -> None:
        if self._clip is not None:
            clip, self._clip = self._clip, None
            clip.publish()

    def _discard_clip(self) -> None:
        if self._clip is not None:
            clip, self._clip = self._clip, None
            clip.discard()


class _Clip:
    """Encode sampled video frames as a playable H.264 MP4."""

    def __init__(self, recordings: IntercomRecordings, av, frame, now: float) -> None:
        self.started = now
        self._recordings = recordings
        self._av = av
        self._path = recordings.prepare()
        self._output = None
        self._source_start_time = frame.time
        self._last_source_time: float | None = None
        self._last_frame_slot = -1
        self._last_pts = -1
        try:
            self._output = av.open(
                str(self._path), "w", format="mp4", options={"movflags": "+faststart"}
            )
            self._video = self._output.add_stream("libx264", rate=_RECORDING_FRAME_RATE)
            scale = min(1, 1280 / frame.width, 720 / frame.height)
            self._video.width = max(2, int(frame.width * scale) // 2 * 2)
            self._video.height = max(2, int(frame.height * scale) // 2 * 2)
            self._video.pix_fmt = "yuv420p"
            self._video.codec_context.time_base = _TIMESTAMP_BASE
            self._video.options = {"preset": "ultrafast", "crf": "26", "tune": "zerolatency"}
        except Exception:
            self.discard()
            raise

    def write(self, frame, preview, now: float) -> None:
        elapsed = self._frame_time(frame, now)
        # Sample fixed time slots so faster streams reach 16 fps without duplicating frames.
        slot = int(elapsed * _RECORDING_FRAME_RATE + 1e-6)
        if slot <= self._last_frame_slot:
            return
        self._last_frame_slot = slot
        owned_frame = preview if preview is not None else _copy_video_frame(self._av, frame)
        video = owned_frame.reformat(
            width=self._video.width, height=self._video.height, format="yuv420p"
        )
        self._last_pts = max(self._last_pts + 1, round(elapsed * 1000))
        video.pts = self._last_pts
        video.time_base = _TIMESTAMP_BASE
        for packet in self._video.encode(video):
            self._output.mux(packet)

    def _frame_time(self, frame, now: float) -> float:
        """Use camera timing while it advances and arrival time otherwise."""
        timestamp = frame.time
        if self._source_start_time is not None and timestamp is not None and (
            self._last_source_time is None or timestamp > self._last_source_time
        ):
            self._last_source_time = timestamp
            elapsed = timestamp - self._source_start_time
            if elapsed >= self._last_pts / 1000:
                return elapsed
        return now - self.started

    def publish(self) -> None:
        """Flush the encoder and publish the closed file."""
        try:
            for packet in self._video.encode():
                self._output.mux(packet)
            self._output.close()
            self._output = None
            self._recordings.publish(self._path)
        except Exception:
            self.discard()
            raise

    def discard(self) -> None:
        """Clean up staging after an encoder or disk failure."""
        if self._output is not None:
            with suppress(Exception):
                self._output.close()
            self._output = None
        with suppress(OSError):
            self._recordings.discard(self._path)


def _copy_video_frame(av, frame):
    """Keep FFmpeg processing independent of the frame relayed to live viewers."""
    copy = av.VideoFrame(frame.width, frame.height, frame.format.name)
    for source, target in zip(frame.planes, copy.planes, strict=True):
        if source.line_size == target.line_size and source.buffer_size == target.buffer_size:
            target.update(source)
            continue
        source_data = memoryview(source)
        target_data = bytearray(target.buffer_size)
        row_size = min(source.line_size, target.line_size)
        for row in range(target.height):
            source_start = row * source.line_size
            target_start = row * target.line_size
            target_data[target_start : target_start + row_size] = source_data[
                source_start : source_start + row_size
            ]
        target.update(target_data)
    return copy


def _grayscale(frame) -> bytes:
    plane = frame.reformat(width=_MOTION_WIDTH, height=_MOTION_HEIGHT, format="gray").planes[0]
    data = bytes(plane)
    return b"".join(
        data[row : row + _MOTION_WIDTH]
        for row in range(0, _MOTION_HEIGHT * plane.line_size, plane.line_size)
    )


def _scene_changed(previous: bytes, current: bytes, min_changed_pixels: int) -> bool:
    differences = [new - old for old, new in zip(previous, current, strict=True)]
    brightness_change = median(differences)
    offsets = [brightness_change] * (256 // _LUMA_BAND_WIDTH)
    # Fit separate offsets for shadows and highlights only when most of the image
    # changes. This keeps small moving objects from being used to estimate exposure.
    if sum(abs(change) >= _MIN_EXPOSURE_CHANGE for change in differences) * 2 >= len(differences):
        bands = [[] for _ in offsets]
        for luma, change in zip(previous, differences, strict=True):
            bands[luma // _LUMA_BAND_WIDTH].append(change)
        for index, band in enumerate(bands):
            if len(band) >= _MIN_LUMA_BAND_SAMPLES:
                offsets[index] = median(band)
    changed = [
        abs(change - offsets[luma // _LUMA_BAND_WIDTH]) >= _MIN_PIXEL_CHANGE
        for luma, change in zip(previous, differences, strict=True)
    ]

    # Isolated pixels can flicker in low light. Only count changes with a direct neighbor.
    area = 0
    for index, pixel_changed in enumerate(changed):
        if not pixel_changed:
            continue
        column = index % _MOTION_WIDTH
        if (
            (column > 0 and changed[index - 1])
            or (column < _MOTION_WIDTH - 1 and changed[index + 1])
            or (index >= _MOTION_WIDTH and changed[index - _MOTION_WIDTH])
            or (index + _MOTION_WIDTH < len(changed) and changed[index + _MOTION_WIDTH])
        ):
            area += 1
            if area >= min_changed_pixels:
                return True
    return False
