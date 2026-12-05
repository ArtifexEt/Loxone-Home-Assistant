"""Keep completed Intercom recordings in Home Assistant's local media storage."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkstemp
from threading import Lock
from time import time
from uuid import NAMESPACE_URL, uuid5

RECORDINGS_DIRECTORY = "loxone_intercom"
RECORDING_RETENTION_DAYS = 7
RECORDING_LIMIT = 100
RECORDING_BYTE_LIMIT = 1024**3

_SECONDS_PER_DAY = 24 * 60 * 60
_CLIP_NAME = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_[a-z0-9_]{8}\.mp4", re.ASCII)


class IntercomRecordings:
    """Stage and keep a limited set of completed clips for one intercom."""

    def __init__(self, media_dir: str | Path, entry_id: str, intercom_id: str) -> None:
        self.relative_directory = Path(
            RECORDINGS_DIRECTORY, _path_component(entry_id), _path_component(intercom_id)
        )
        self._media_dir = Path(os.path.abspath(media_dir))
        self._directory = self._media_dir / self.relative_directory
        self._staging_dir = self._directory / ".staging"
        self._active: set[Path] = set()
        self._lock = Lock()

    def prepare(self) -> Path:
        """Create a unique private path for one in-progress MP4."""
        with self._lock:
            self._check_directory()
            self._staging_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._prune()
            timestamp = datetime.now(UTC).strftime("%Y-%m-%d_%H-%M-%SZ_")
            fd, name = mkstemp(prefix=timestamp, suffix=".mp4", dir=self._staging_dir)
            os.close(fd)
            temporary = Path(name)
            self._active.add(temporary)
            return temporary

    def publish(self, temporary: Path) -> Path:
        """Make a closed recording available in Local media in one rename."""
        with self._lock:
            self._check_directory()
            if temporary not in self._active:
                raise OSError("Unknown Intercom recording staging file")
            info = temporary.lstat()
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= RECORDING_BYTE_LIMIT:
                raise OSError("Invalid Intercom recording file")
            self._prune(incoming_size=info.st_size)
            published = temporary.replace(self._directory / temporary.name)
            self._active.remove(temporary)
            return published

    def discard(self, temporary: Path) -> None:
        """Release an unfinished recording owned by this archive."""
        with self._lock:
            if temporary in self._active:
                self._check_directory()
                temporary.unlink(missing_ok=True)
                self._active.remove(temporary)

    def prune(self) -> None:
        """Remove expired clips and abandoned staging files."""
        with self._lock:
            self._check_directory()
            self._prune()

    def _check_directory(self) -> None:
        expected = self._media_dir.resolve() / self.relative_directory
        if self._directory.resolve() != expected or self._staging_dir.resolve() != expected / ".staging":
            raise OSError("Intercom recording directory contains a symbolic link")

    def _prune(self, incoming_size: int = 0) -> None:
        now = time()
        expires_before = now - RECORDING_RETENTION_DAYS * _SECONDS_PER_DAY
        clips = sorted(_clips(self._directory), reverse=True)
        count = int(incoming_size > 0)
        size = incoming_size
        for modified, path, clip_size in clips:
            if modified < expires_before or count >= RECORDING_LIMIT or size + clip_size > RECORDING_BYTE_LIMIT:
                path.unlink(missing_ok=True)
            else:
                count += 1
                size += clip_size

        for modified, path, _ in _clips(self._staging_dir):
            if modified < now - _SECONDS_PER_DAY and path not in self._active:
                path.unlink(missing_ok=True)


def _clips(directory: Path) -> Iterator[tuple[float, Path, int]]:
    try:
        paths = list(directory.iterdir())
    except FileNotFoundError:
        return
    for path in paths:
        if not _CLIP_NAME.fullmatch(path.name):
            continue
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            yield info.st_mtime, path, info.st_size


def _path_component(value: str) -> str:
    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}", value):
        return value
    return str(uuid5(NAMESPACE_URL, value))
