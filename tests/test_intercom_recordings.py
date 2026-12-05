"""Verify Intercom clips are published privately and retained within limits."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest.mock import patch

from tests._loader import load_integration_module

recordings = load_integration_module("custom_components.loxone_home_assistant.intercom_recordings")


class IntercomRecordingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = recordings.IntercomRecordings(self.root, "entry-id", "intercom-id")
        self.archive = self.root / "loxone_intercom" / "entry-id" / "intercom-id"

    def test_only_completed_files_appear_in_local_media(self) -> None:
        working = self.store.prepare()
        working.write_bytes(b"video")

        self.assertEqual(self.root / self.store.relative_directory, self.archive)
        self.assertEqual(working.parent, self.archive / ".staging")
        self.assertEqual(list(self.archive.glob("*.mp4")), [])

        published = self.store.publish(working)
        self.store.discard(working)

        self.assertEqual(published.parent, self.archive)
        self.assertEqual(published.read_bytes(), b"video")
        self.assertFalse(working.exists())

    def test_prunes_abandoned_and_expired_files_without_removing_active_files(self) -> None:
        working = self.store.prepare()
        abandoned = self.store.prepare()
        expired = self._publish(b"old")
        other_file = self.archive / "saved-by-user.mp4"
        other_file.write_bytes(b"keep")
        old = time() - 9 * 24 * 60 * 60
        for path in (working, abandoned, expired, other_file):
            os.utime(path, (old, old))

        self.store.prune()
        self.assertTrue(working.exists())
        self.assertTrue(abandoned.exists())
        self.assertFalse(expired.exists())
        self.assertTrue(other_file.exists())
        self.store.discard(working)

        restarted_store = recordings.IntercomRecordings(self.root, "entry-id", "intercom-id")
        restarted_store.prune()
        self.assertFalse(abandoned.exists())

    def test_count_and_byte_limits_keep_newest_clips(self) -> None:
        with patch.object(recordings, "RECORDING_LIMIT", 2):
            oldest = self._publish(b"oldest")
            middle = self._publish(b"middle")
            now = time()
            os.utime(oldest, (now - 2, now - 2))
            os.utime(middle, (now - 1, now - 1))
            newest = self._publish(b"newest")

        self.assertFalse(oldest.exists())
        self.assertTrue(middle.exists())
        self.assertTrue(newest.exists())

        with patch.object(recordings, "RECORDING_BYTE_LIMIT", 9):
            self.store.prune()

        self.assertFalse(middle.exists())
        self.assertTrue(newest.exists())

    def _publish(self, data: bytes) -> Path:
        working = self.store.prepare()
        working.write_bytes(data)
        return self.store.publish(working)
