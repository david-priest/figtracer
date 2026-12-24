"""The one way a note is rewritten: `edit_note(path, edit)`.

Several commands, and several agents, edit the notes of one experiment at the same time. A note
opened for writing is empty until the write ends, so a second command that read it then wrote
back only its own block, and one that had read it earlier dropped what the first had added. A
full disk or a kill during the write left a cut-off note and no other copy.

The lock is a file in the state folder, not beside the note: a vault is often a synced drive.
It holds back figtracer, labkit and figtools, not Obsidian or a text editor, so the note is also
compared with what was read just before it is replaced, and the edit starts again when it has
changed. The module is here because figtools can be used without labkit; labkit and figtracer
import it from here, and it needs only the standard library.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import os
import sys
import time
import unicodedata
from typing import Callable

try:
    import fcntl
except ImportError:          # Windows: no lock, only the comparison before the replace
    fcntl = None

TRIES = 10


class NotWritten(SystemExit, Exception):
    """The note was left as it was. A command ends with the message; code that reports a failure
    and carries on (`except Exception`) can do so here too."""


@contextlib.contextmanager
def _locked(real: str, key: str):
    folder = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                          "figtracer", "note-locks")
    try:
        os.makedirs(folder, exist_ok=True)
        # Two digits of the key, so that there are never more than 256 lock files. Two notes that
        # share one wait for each other.
        fh = open(os.path.join(folder, key[:2] + ".lock"), "w")
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
    except OSError as err:
        raise NotWritten(f"{real} was not written: no lock could be taken in {folder} ({err.strerror})") from None
    with fh:
        yield                # closing the file releases the lock


def _read(path: str) -> bytes | None:
    """The file's bytes, or None when there is no such file. Opened as for writing, so that a
    write-protected note is refused: replacing a file needs only its folder's permission."""
    try:
        with open(path, "r+b") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def _copy_metadata(real: str, tmp: str) -> None:
    """Give the still empty TMP the note's mode and, on macOS, its creation date and its
    extended attributes (Finder tags)."""
    was = os.stat(real)
    os.chmod(tmp, was.st_mode & 0o7777)
    if sys.platform == "darwin":
        import ctypes
        ctypes.CDLL(None).copyfile(os.fsencode(real), os.fsencode(tmp), None, 4)   # COPYFILE_XATTR
        # A modification time before the creation date moves that date back to it.
        os.utime(tmp, (was.st_birthtime, was.st_birthtime))


def edit_note(path: str, edit: Callable[[str], str | None], create: bool = False) -> str | None:
    """Replace the text of the note at PATH with `edit(text)` and return that. Nothing is written
    when `edit` returns None or the text it was given; an exception in it leaves the note as it
    was. `edit` runs again on the new text when the note changed meanwhile, so it must work from
    its argument. A note that is not there is an error, or an empty text with `create`.

    A link is followed. UTF-8; a note whose lines all end in CRLF keeps them, and keeps its mode."""
    real = os.path.realpath(path)
    # One key for a note however its path is spelled: a Mac's disk ignores letter case and the
    # Unicode form of accents and kana.
    key = hashlib.sha256(os.fsencode(unicodedata.normalize("NFC", real).casefold())).hexdigest()
    # One name per note, used under its lock: what a killed command left is replaced by the next.
    tmp = os.path.join(os.path.dirname(real), f".figtracer-{key[:16]}.tmp")
    with _locked(real, key):
        for attempt in range(TRIES):
            if attempt:
                time.sleep(0.1)
            old = _read(real)
            if old is None and not create:
                raise FileNotFoundError(f"no such note: {path}")
            if old == b"" and os.path.getsize(real):
                continue     # empty to read, but not empty: never the base of an edit
            reader = io.TextIOWrapper(io.BytesIO(old or b""), encoding="utf-8")
            text = reader.read()
            new = edit(text)
            if new is None or new == text:
                return new
            try:
                with open(tmp, "w", encoding="utf-8",
                          newline="\r\n" if reader.newlines == "\r\n" else "\n") as fh:
                    if old is not None:
                        _copy_metadata(real, tmp)
                    fh.write(new)
                    fh.flush()
                    os.fsync(fh.fileno())
                if _read(real) == old:
                    os.replace(tmp, real)
                    return new
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
    raise NotWritten(f"{path} was not written: it kept changing, or could not be read, while it was edited")
