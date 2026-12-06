"""Verify motion detection and playback of locally encoded clips."""

from __future__ import annotations

import asyncio
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests._loader import load_integration_module

try:
    import av
except ImportError:
    av = None

motion = load_integration_module("custom_components.loxone_home_assistant.intercom_motion")

_EXPOSURE_LEVELS = ((18, 52, 105, 172), (43, 92, 175, 245), (70, 137, 231, 254))


class MotionDetectionTests(unittest.TestCase):
    def test_detects_local_changes_and_ignores_uniform_brightness(self) -> None:
        pixels = motion._MOTION_WIDTH * motion._MOTION_HEIGHT
        initial = bytes([50]) * pixels
        brighter = bytes([100]) * pixels
        tiny_change = bytes([180]) * 12 + initial[12:]
        moving_patch = bytes([180]) * 300 + brighter[300:]

        self.assertFalse(motion._scene_changed(initial, brighter, 156))
        self.assertFalse(motion._scene_changed(initial, tiny_change, 156))
        self.assertTrue(motion._scene_changed(brighter, moving_patch, 156))

    def test_ignores_exposure_and_contrast_changes_in_a_stationary_scene(self) -> None:
        previous, brighter, brightest = map(_textured_luma, _EXPOSURE_LEVELS)

        self.assertFalse(motion._scene_changed(previous, brighter, 156))
        self.assertFalse(motion._scene_changed(brighter, brightest, 156))
        self.assertFalse(motion._scene_changed(brightest, brighter, 156))

    def test_detects_a_coherent_patch_during_an_exposure_change(self) -> None:
        previous = _textured_luma(_EXPOSURE_LEVELS[0])
        current = bytearray(_textured_luma(_EXPOSURE_LEVELS[1]))
        for row in range(24, 38):
            start = row * motion._MOTION_WIDTH + 27
            current[start : start + 14] = bytes([7]) * 14

        self.assertTrue(motion._scene_changed(previous, bytes(current), 156))

    def test_ignores_isolated_bright_pixels_at_high_sensitivity(self) -> None:
        previous = bytes([70]) * (motion._MOTION_WIDTH * motion._MOTION_HEIGHT)
        current = bytearray(previous)
        for row in range(3, motion._MOTION_HEIGHT, 6):
            for column in range(4, motion._MOTION_WIDTH, 8):
                current[row * motion._MOTION_WIDTH + column] = 245

        self.assertFalse(motion._scene_changed(previous, bytes(current), 78))


class MotionMonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_unload_waits_for_processing_before_finalizing_and_closing_peer(self) -> None:
        loop = asyncio.get_running_loop()
        processing = loop.create_future()
        media_job_started = asyncio.Event()
        finish = Mock()

        def executor(job, *args):
            if job is finish:
                self.assertTrue(processing.done())
                job()
                complete = loop.create_future()
                complete.set_result(None)
                return complete
            media_job_started.set()
            return processing

        track = SimpleNamespace(recv=AsyncMock(), stop=Mock())
        peer = SimpleNamespace(video_track=object(), async_close=AsyncMock())
        relay = SimpleNamespace(subscribe=Mock(return_value=track))
        recordings = Mock()
        options = _motion_options(sensitivity="high")
        monitor = motion.IntercomMotionMonitor(
            SimpleNamespace(async_add_executor_job=executor), object(), "device", recordings, Mock(), options
        )
        with (
            patch.object(motion.IntercomPeer, "async_connect", return_value=peer),
            patch.object(
                motion, "_MotionCapture", return_value=SimpleNamespace(process=Mock(), finish=finish)
            ) as capture,
        ):
            media = SimpleNamespace(MediaRelay=lambda: relay)
            watcher = asyncio.create_task(monitor._async_capture(media, None))
            await asyncio.wait_for(media_job_started.wait(), timeout=1)
            self.assertEqual(monitor.video_source, (peer, relay))

            watcher.cancel()
            await asyncio.sleep(0)
            self.assertFalse(watcher.done())
            self.assertFalse(processing.cancelled())
            processing.set_result((True, object()))
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(watcher, timeout=1)

        self.assertIsNone(monitor.video_source)
        self.assertFalse(monitor.available)
        capture.assert_called_once_with(recordings, None, options)
        finish.assert_called_once()
        track.stop.assert_called_once()
        peer.async_close.assert_awaited_once()


@unittest.skipIf(av is None, "PyAV is required to verify MP4 playback")
class MotionRecordingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.recordings = motion.IntercomRecordings(self.media_dir, "entry", "door")
        self.capture = motion._MotionCapture(self.recordings, av, _motion_options())
        self.clips_dir = Path(self.media_dir) / self.recordings.relative_directory

    def test_motion_yields_a_playable_silent_clip_with_original_frame_untouched(self) -> None:
        still = _frame()
        start = _frame(patch=0)
        moved = _frame(patch=40)

        self.assertFalse(self.capture.process(still, 1)[0])
        self.assertFalse(self.capture.process(start, 1.15)[0])
        self.assertTrue(self.capture.process(moved, 1.30)[0])
        self.assertTrue(self.capture.process(moved, 1.55)[0])
        self.assertTrue(self.capture.process(moved, 2.80)[0])
        self.assertEqual(list(self.clips_dir.glob("*.mp4")), [])
        self.assertFalse(self.capture.process(moved, 6.40)[0])

        [file] = self.clips_dir.glob("*.mp4")
        with av.open(str(file)) as recording:
            self.assertEqual(len(recording.streams.audio), 0)
            self.assertEqual(recording.streams.video[0].codec_context.name, "h264")
            frames = list(recording.decode(video=0))
        self.assertEqual(len(frames), 3)
        self.assertAlmostEqual(frames[0].time, 0)
        self.assertAlmostEqual(frames[-1].time, 1.5)
        self.assertEqual(moved.pts, 90000)
        self.assertEqual(moved.time_base, Fraction(1, 90000))

    def test_two_exposure_steps_do_not_start_a_recording(self) -> None:
        frames = [_frame(luma_pixels=_textured_luma(levels)) for levels in _EXPOSURE_LEVELS]
        states = [
            self.capture.process(frame, now)[0]
            for frame, now in zip(frames, (1, 1.125, 1.25), strict=True)
        ]
        self.capture.finish()

        self.assertEqual(states, [False, False, False])
        self.assertEqual(list(self.clips_dir.glob("*.mp4")), [])

    def test_stream_end_and_duration_limit_publish_the_current_clip(self) -> None:
        still, left, right = _frame(), _frame(patch=0), _frame(patch=40)
        self.capture.process(still, 1)
        self.capture.process(left, 1.15)
        self.capture.process(right, 1.30)
        self.capture.process(left, 31.50)

        self.assertEqual(len(list(self.clips_dir.glob("*.mp4"))), 1)

        self.capture.finish()

        self.assertEqual(len(list(self.clips_dir.glob("*.mp4"))), 2)
        self.assertEqual(list((self.clips_dir / ".staging").iterdir()), [])

    def test_sensitivity_changes_the_trigger_area_and_still_requires_two_changes(self) -> None:
        still = _frame()
        cases = (
            ("high", 10, True),
            ("normal", 10, False),
            ("normal", 14, True),
            ("low", 14, False),
            ("low", 18, True),
        )
        for sensitivity, patch_size, detected in cases:
            with self.subTest(sensitivity=sensitivity, patch_size=patch_size):
                capture = motion._MotionCapture(
                    self.recordings, av, _motion_options(sensitivity=sensitivity)
                )
                changed = _frame(patch=0, patch_size=patch_size)
                self.assertFalse(capture.process(still, 1)[0])
                self.assertFalse(capture.process(changed, 1.15)[0])
                self.assertEqual(capture.process(still, 1.30)[0], detected)
                capture.finish()

    def test_custom_clip_duration_and_hold_publish_at_configured_times(self) -> None:
        capture = motion._MotionCapture(
            self.recordings, av, _motion_options(hold_seconds=3, clip_duration=15)
        )
        still, left, right = _frame(), _frame(patch=0), _frame(patch=40)
        capture.process(still, 1)
        capture.process(left, 1.15)
        capture.process(right, 1.30)
        for when, frame in ((3, left), (5, right), (7, left), (9, right), (11, left), (13, right), (15, left)):
            self.assertTrue(capture.process(frame, when)[0])
        self.assertEqual(list(self.clips_dir.glob("*.mp4")), [])

        self.assertTrue(capture.process(right, 16.4)[0])
        self.assertEqual(len(list(self.clips_dir.glob("*.mp4"))), 1)

        self.assertTrue(capture.process(right, 19.2)[0])
        self.assertFalse(capture.process(right, 19.6)[0])
        self.assertEqual(len(list(self.clips_dir.glob("*.mp4"))), 2)

    def test_motion_detection_uses_only_sampled_frames(self) -> None:
        still, left, right = _frame(), _frame(patch=0), _frame(patch=40)

        self.assertFalse(self.capture.process(still, 1)[0])
        self.assertEqual(self.capture.process(left, 1.03, detect_motion=False), (False, None))
        self.assertFalse(self.capture.process(still, 1.125)[0])
        self.assertEqual(self.capture.process(left, 1.16, detect_motion=False), (False, None))
        self.assertFalse(self.capture.process(left, 1.25)[0])
        self.assertTrue(self.capture.process(right, 1.375)[0])
        self.assertEqual(self.capture.process(still, 1.41, detect_motion=False), (True, None))
        self.capture.finish()

    def test_clip_caps_source_frame_rates_without_duplicating_frames(self) -> None:
        still, left, right = _frame(), _frame(patch=0), _frame(patch=40)
        for source_fps in (32, 25, 16, 12):
            with self.subTest(source_fps=source_fps):
                recordings = motion.IntercomRecordings(self.media_dir, "entry", f"source-{source_fps}")
                capture = motion._MotionCapture(recordings, av, _motion_options())
                capture.process(still, 1)
                capture.process(left, 1.125)
                for index in range(source_fps * 2):
                    right.pts = 100 * source_fps + index
                    right.time_base = Fraction(1, source_fps)
                    arrival = 1.25 + (index / source_fps) * 1.1
                    active, _ = capture.process(right, arrival, detect_motion=index == 0)
                    self.assertTrue(active)
                capture.finish()

                directory = Path(self.media_dir) / recordings.relative_directory
                [clip] = directory.glob("*.mp4")
                with av.open(str(clip)) as recording:
                    frame_times = [frame.time for frame in recording.decode(video=0)]
                self.assertEqual(len(frame_times), 2 * min(source_fps, 16))
                slots = set()
                for timestamp in frame_times:
                    source_index = round(timestamp * source_fps)
                    self.assertAlmostEqual(timestamp, source_index / source_fps, delta=0.001)
                    self.assertLess(source_index, 2 * source_fps)
                    slots.add((source_index * 16) // source_fps)
                self.assertEqual(len(slots), len(frame_times))


def _motion_options(sensitivity: str = "normal", hold_seconds: int = 5, clip_duration: int = 30):
    return SimpleNamespace(sensitivity=sensitivity, hold_seconds=hold_seconds, clip_duration=clip_duration)


def _textured_luma(levels: tuple[int, ...]) -> bytes:
    return bytes(
        levels[(column // 12 + row // 9) % len(levels)]
        for row in range(motion._MOTION_HEIGHT)
        for column in range(motion._MOTION_WIDTH)
    )


def _frame(patch: int | None = None, patch_size: int = 24, *, luma_pixels: bytes | None = None):
    frame = av.VideoFrame(96, 54, "yuv420p")
    luma = frame.planes[0]
    data = bytearray([90]) * luma.buffer_size
    if luma_pixels is not None:
        for row in range(frame.height):
            source = row * frame.width
            target = row * luma.line_size
            data[target : target + frame.width] = luma_pixels[source : source + frame.width]
    if patch is not None:
        for row in range(patch_size):
            start = row * luma.line_size + patch
            data[start : start + patch_size] = bytes([200]) * patch_size
    luma.update(data)
    for plane in frame.planes[1:]:
        plane.update(bytes([128]) * plane.buffer_size)
    frame.pts = 90000
    frame.time_base = Fraction(1, 90000)
    return frame
