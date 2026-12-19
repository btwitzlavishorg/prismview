"""Directory scanning, sorting, and search filtering for large image folders."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from prismview.core.registry import ALL_SUPPORTED_EXTENSIONS

_NATURAL_RE = re.compile(r"(\d+)")


class SortField(str, Enum):
    NAME = "name"
    SIZE = "size"
    DATE = "date"
    FORMAT = "format"


@dataclass(frozen=True)
class DirectoryEntry:
    path: Path
    name: str
    ext: str
    size: int
    mtime: float


def _natural_key(text: str) -> list[int | str]:
    parts = _NATURAL_RE.split(text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def scan_directory(directory: Path) -> list[DirectoryEntry]:
    """Scan a directory for supported image files using fast os.scandir."""
    entries: list[DirectoryEntry] = []
    if not directory.is_dir():
        return entries

    try:
        with os.scandir(directory) as it:
            for entry in it:
                try:
                    if not entry.is_file(follow_symlinks=True):
                        continue
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext not in ALL_SUPPORTED_EXTENSIONS:
                        continue
                    st = entry.stat(follow_symlinks=True)
                    entries.append(
                        DirectoryEntry(
                            path=Path(entry.path),
                            name=entry.name,
                            ext=ext.lstrip(".").upper(),
                            size=st.st_size,
                            mtime=st.st_mtime,
                        )
                    )
                except OSError:
                    continue
    except OSError:
        return []
    return entries


def filter_and_sort(
    entries: list[DirectoryEntry],
    *,
    query: str = "",
    sort_by: SortField = SortField.NAME,
    descending: bool = False,
) -> list[DirectoryEntry]:
    """Filter entries by search query and sort by the selected field."""
    q = query.strip().lower()
    filtered = [e for e in entries if q in e.name.lower() or q in e.ext.lower()] if q else list(entries)

    if sort_by == SortField.NAME:
        filtered.sort(key=lambda e: _natural_key(e.name), reverse=descending)
    elif sort_by == SortField.SIZE:
        filtered.sort(key=lambda e: (e.size, e.name.lower()), reverse=descending)
    elif sort_by == SortField.DATE:
        filtered.sort(key=lambda e: (e.mtime, e.name.lower()), reverse=descending)
    elif sort_by == SortField.FORMAT:
        filtered.sort(key=lambda e: (e.ext, _natural_key(e.name)), reverse=descending)
    return filtered
