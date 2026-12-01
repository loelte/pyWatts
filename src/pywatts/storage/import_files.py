"""Find and read activities in files, folders and zip archives. Nothing is extracted to disk."""

from __future__ import annotations

import gzip
import hashlib
import io
import posixpath
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO

from pywatts.storage import strava_export
from pywatts.storage.repo import ImportedRide

MAX_FILE_BYTES = 64 * 1024 * 1024  # uncompressed
_FIT = (".fit", ".fit.gz")
_XML = (".tcx", ".gpx", ".tcx.gz", ".gpx.gz")


@dataclass(frozen=True)
class FileResult:
    """One activity, or the reason there is none."""

    name: str
    sha256: str = ""
    ride: ImportedRide | None = None
    source: str = "file"
    skipped: bool = False  # a known format that cannot be imported (none at the moment)
    error: str = ""

    @property
    def external_id(self) -> str:
        return f"sha256:{self.sha256}"  # cannot collide with ids of a service


def read_files(paths: Iterable[Path]) -> Iterator[FileResult]:
    """Lazy; a bad file yields an error and the rest goes on."""
    for path in paths:
        try:
            if path.is_dir() and (path / strava_export.NAME).is_file():
                yield from _read_export(
                    [p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()],
                    lambda name, root=path: (root / name).open("rb"),
                )
            elif path.is_dir():
                yield from read_files(sorted(p for p in path.rglob("*") if p.is_file()))
            elif path.suffix.lower() == ".zip":
                yield from _read_zip(path)
            elif _wanted(path.name):
                with path.open("rb") as stream:
                    yield _read(path.name, stream)
        except Exception as e:
            yield FileResult(path.name, error=f"{type(e).__name__}: {e}")


def _read_zip(path: Path | IO[bytes], sport: str | None = None) -> Iterator[FileResult]:
    with zipfile.ZipFile(path) as archive:
        names = [info.filename for info in archive.infolist() if not info.is_dir()]
        if any(posixpath.basename(n) == strava_export.NAME for n in names):
            yield from _read_export(names, archive.open)
            return
        for info in archive.infolist():
            name = info.filename
            if info.is_dir() or not _wanted(name):
                continue
            try:
                with archive.open(info) as stream:
                    yield _read(name, stream, sport)
            except Exception as e:
                yield FileResult(name, error=f"{type(e).__name__}: {e}")


def _read_export(names: list[str], open_file: Callable[[str], IO[bytes]]) -> Iterator[FileResult]:
    """A Strava data export: every activity its activities.csv lists, with the title and sport
    given there. One without a file, or whose file has no track (e.g. entered by hand): sport,
    time and duration from the list. Routes and other files of the export are left out."""
    csv_name = min((n for n in names if posixpath.basename(n) == strava_export.NAME), key=len)
    root = posixpath.dirname(csv_name)
    try:
        with open_file(csv_name) as stream:
            entries = strava_export.read_entries(_limited(stream))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        yield FileResult(csv_name, error=str(e))
        return
    present = set(names)
    listed: set[str] = set()
    for entry in entries:
        path = posixpath.join(root, entry.file) if entry.file else ""
        listed.add(path)
        found: FileResult | None = None
        if path in present and _wanted(path):
            try:
                with open_file(path) as stream:
                    found = _read(path, stream, entry.sport)
            except Exception as e:
                found = FileResult(path, error=f"{type(e).__name__}: {e}")
            if found.ride is not None:
                ride = replace(found.ride, title=entry.title or found.ride.title)
                yield replace(found, ride=ride)
                continue
        name = path or f"{entry.title or 'activity'} ({entry.activity_id})"
        try:
            ride = strava_export.activity(entry)
        except ValueError as e:
            yield found or FileResult(name, error=str(e))
            continue
        yield FileResult(name, entry.sha256, ride)
    activities = posixpath.join(root, "activities/")
    for name in sorted(n for n in names if n not in listed and n.startswith(activities)):
        if _wanted(name):
            try:
                with open_file(name) as stream:
                    yield _read(name, stream)
            except Exception as e:
                yield FileResult(name, error=f"{type(e).__name__}: {e}")


def _wanted(name: str) -> bool:
    return name.lower().endswith(_FIT + _XML)


def _read(name: str, stream: IO[bytes], sport: str | None = None) -> FileResult:
    try:
        data = _limited(stream)
        if name.lower().endswith(".gz"):
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as unzipped:
                data = _limited(unzipped)
    except (OSError, EOFError, RuntimeError, ValueError, zipfile.BadZipFile) as e:
        return FileResult(name, error=str(e))
    return read_bytes(name, data, sport)


def read_archive(name: str, data: bytes, sport: str | None = None) -> FileResult:
    """The ride in a zip archive, or in a plain FIT file. sport: what the service reports,
    for files that do not tell."""
    if not data.startswith(b"PK"):
        return read_bytes(name, data, sport)
    first: FileResult | None = None
    try:
        for result in _read_zip(io.BytesIO(data), sport):
            if result.ride is not None:
                return result
            first = first or result
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        return FileResult(name, error=str(e))
    return first or FileResult(name, error="there is no FIT file in the archive")


def read_bytes(name: str, data: bytes, sport: str | None = None) -> FileResult:
    """A FIT file, or GPX/TCX by the name."""
    from pywatts.storage.fit_import import GARMIN, WAHOO, ZWIFT, parse_fit  # slow to load
    from pywatts.storage.xml_import import parse_gpx, parse_tcx

    digest = hashlib.sha256(data).hexdigest()
    kind = name.lower().removesuffix(".gz")
    parse = (
        parse_gpx if kind.endswith(".gpx") else parse_tcx if kind.endswith(".tcx") else parse_fit
    )
    try:
        ride = parse(data, sport)
    except ValueError as e:
        return FileResult(name, digest, error=str(e))
    source = {ZWIFT: "zwift", WAHOO: "wahoo", GARMIN: "garmin"}.get(ride.manufacturer, "file")
    return FileResult(name, digest, ride, source)


def _limited(stream: IO[bytes]) -> bytes:
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("the file is too large")
    return data
