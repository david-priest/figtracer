"""`figtracer new --protocol-from <entry>`: start an experiment's protocol from a library entry.

A protocol is never written from a blank file; it starts as a copy of the closest entry of the
lab's protocol library (the folder `protokit library` collects into, with an `index.json`). The
copy needs the entry's bundle inputs, not just its YAML: a protocol that declares
`protocol_baseline` names a snapshot file, and one with `output_delivery.assets` names files,
both relative to the experiment root, and a copy without them does not build. The previous run's
outputs in the bundle (workbook, shadow, run overview, delivery manifest, review receipt) belong
to that run and are not copied.

The copy also records where it came from, so protokit's carry-forward audit has a predecessor
even for the first experiment of a project, which has no sibling runs to compare with. A verbatim
snapshot of the entry's protocol is kept as `protocol/<entry> (library copy, <date>).yaml.bak`,
and the new `protocol.yaml` gains

    carry_forward_from:
      library: <entry>
      snapshot: protocol/<entry> (library copy, <date>).yaml.bak
      sha256: <SHA-256 of the snapshot>

which protokit reads. `meta.experiment_id` is set to the new id, because a copy that keeps its
predecessor's id is filed under that id when it is deposited back into the library. The copy
drops `value_changes` and `value_removals`: they gave the reasons the source differed from its
own predecessor, and against the snapshot an unchanged copy has no differences, so the audit
reported every one as stale and stopped the build (24 in one entry). The snapshot keeps them.

Everything is read and checked before the experiment tree is created (`plan`); `write` only
copies what the plan names.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import yaml

KEY = "carry_forward_from"
# Reasons the source differed from its own predecessor; see the module docstring.
_DROPPED = ("value_changes", "value_removals")
_MARK = "# Written by figtracer new --protocol-from"


def _entries(library: str) -> list[dict]:
    index = os.path.join(library, "index.json")
    try:
        with open(index, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise ValueError(f"--protocol-from: cannot read the library index {index}: "
                         f"{exc.strerror or exc}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"--protocol-from: {index} is not valid JSON: {exc}") from None
    entries = data.get("entries") if isinstance(data, dict) else data
    return [e for e in entries or [] if isinstance(e, dict)]


def find_entry(library: str, name: str) -> dict:
    """The index entry named NAME (its `name`, which is also its file stem)."""
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"--protocol-from {name!r} is not a library entry name")
    entries = _entries(library)
    for e in entries:
        if (e.get("name") or e.get("id")) == name:
            return e
    known = sorted(str(e.get("name") or e.get("id")) for e in entries)
    raise ValueError(f"--protocol-from: no entry {name!r} in {library}/index.json. "
                     f"Entries: {', '.join(known) if known else '(none)'}")


def _contained(base: Path, raw, label: str) -> tuple[str, Path]:
    """A root-relative file inside BASE, as (posix relative path, absolute path)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"--protocol-from: {label} must be a root-relative file path")
    rel = Path(raw)
    if rel.is_absolute() or ".." in rel.parts or "\\" in raw:
        raise ValueError(f"--protocol-from: {label} is not inside the experiment: {raw}")
    path = (base / rel).resolve()
    if not path.is_relative_to(base.resolve()) or not path.is_file():
        raise ValueError(f"--protocol-from: {label} is missing from the library bundle: {raw}")
    return rel.as_posix(), path


def _drop_key(text: str, key: str) -> str:
    """TEXT without its top-level KEY block, and without the comment line this module writes
    above it. Only block or single-line mappings at column 0 are top-level keys."""
    out: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        if skipping:
            if not line.strip() or line[0] in " \t":
                continue
            skipping = False
        if re.match(re.escape(key) + r"\s*:", line):
            while out and out[-1].startswith(_MARK):
                out.pop()
            skipping = True
            continue
        out.append(line)
    return "".join(out)


def _set_meta_id(text: str, exp_id: str) -> str:
    """TEXT with `meta.experiment_id` set to EXP_ID, a trailing comment kept. Unchanged when the
    top-level `meta:` block has no experiment_id line at its first indentation."""
    lines = text.splitlines(keepends=True)
    in_meta, indent = False, None
    for i, line in enumerate(lines):
        if not in_meta:
            in_meta = bool(re.match(r"meta\s*:\s*(#.*)?$", line.rstrip("\r\n")))
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] not in " \t":
            break
        lead = len(line) - len(line.lstrip(" \t"))
        indent = lead if indent is None else indent
        if lead != indent:
            continue
        m = re.match(r"(\s+)experiment_id\s*:\s*(.*?)(\s+#.*)?$", line.rstrip("\r\n"))
        if m:
            end = line[len(line.rstrip("\r\n")):]
            lines[i] = f"{m.group(1)}experiment_id: {json.dumps(exp_id)}{m.group(3) or ''}{end}"
            break
    return "".join(lines)


def plan(library: str, name: str, exp_id: str, date: str) -> dict:
    """Read and check everything `--protocol-from NAME` will write, before anything is created.

    Returns {"entry", "files": {root-relative dest: absolute source}, "snapshot": root-relative
    path, "snapshot_bytes", "protocol_text", "source_protocol"}. The protocol always lands at
    `protocol/protocol.yaml`, whichever layout the source had; baseline and asset files keep their
    root-relative paths, which is how protokit resolves them.
    """
    library = os.path.expanduser(library)
    entry = find_entry(library, name)
    lib = Path(library)
    if entry.get("bundle") and entry.get("bundle_protocol") and (lib / entry["bundle"]).is_dir():
        base = (lib / entry["bundle"]).resolve()
        _, src = _contained(base, os.path.relpath(lib / entry["bundle_protocol"], lib / entry["bundle"]),
                            "the bundled protocol")
    elif entry.get("file"):
        # An index written before bundles: the flat copy only. A baseline or asset it names is
        # then refused below rather than copied from nowhere.
        base, src = None, (lib / entry["file"]).resolve()
        if not src.is_file():
            raise ValueError(f"--protocol-from: {src} is missing from the library")
    else:
        raise ValueError(f"--protocol-from: entry {name!r} names no protocol file in the index")

    raw = src.read_bytes()
    try:
        cfg = yaml.safe_load(raw) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"--protocol-from: {src} does not parse: {exc}") from None
    if not isinstance(cfg, dict):
        raise ValueError(f"--protocol-from: {src} is not a protocol mapping")

    files: dict[str, str] = {}
    wanted = []
    baseline = cfg.get("protocol_baseline")
    if isinstance(baseline, dict):
        wanted.append((baseline.get("path"), "protocol_baseline.path"))
    delivery = cfg.get("output_delivery")
    assets = delivery.get("assets", []) if isinstance(delivery, dict) else []
    for i, asset in enumerate(assets if isinstance(assets, list) else []):
        wanted.append((asset, f"output_delivery.assets[{i}]"))
    for raw_path, label in wanted:
        if base is None:
            raise ValueError(f"--protocol-from: entry {name!r} has no bundle, so its {label} "
                             f"({raw_path}) cannot be copied; re-collect the library with protokit")
        rel, path = _contained(base, raw_path, label)
        files[rel] = str(path)

    snapshot = f"protocol/{name} (library copy, {date}).yaml.bak"
    if snapshot in files or "protocol/protocol.yaml" in files:
        raise ValueError(f"--protocol-from: a bundled file would overwrite {snapshot} or the protocol")

    text = raw.decode("utf-8")
    for key in (KEY, *_DROPPED):
        text = _drop_key(text, key)
    text = _set_meta_id(text, exp_id)
    if not text.endswith("\n"):
        text += "\n"
    record = {"library": name, "snapshot": snapshot, "sha256": hashlib.sha256(raw).hexdigest()}
    text += (f"\n{_MARK}: the protocol this one was copied from, kept verbatim as the snapshot.\n"
             f"{KEY}:\n" + "".join(f"  {k}: {json.dumps(v, ensure_ascii=False)}\n"
                                    for k, v in record.items()))
    try:
        check = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"--protocol-from: the copy of {src} would not parse: {exc}") from None
    if not isinstance(check, dict) or check.get(KEY) != record or any(k in check for k in _DROPPED):
        raise ValueError(f"--protocol-from: {src} has a {KEY}, value_changes or value_removals "
                         "this copy cannot replace")

    source = None
    if entry.get("from") and entry.get("source"):
        source = os.path.join(entry["from"], entry["source"])
    return {"entry": name, "files": files, "snapshot": snapshot, "snapshot_bytes": raw,
            "protocol_text": text, "source_protocol": source}


def write(p: dict, exp_root: str) -> str:
    """Write a plan into EXP_ROOT; returns the new protocol.yaml. Nothing there is replaced."""
    targets = {"protocol/protocol.yaml": None, p["snapshot"]: None, **p["files"]}
    clash = [rel for rel in targets if os.path.exists(os.path.join(exp_root, rel))]
    if clash:
        raise ValueError(f"--protocol-from: {exp_root} already holds {', '.join(clash)}")
    for rel, src in p["files"].items():
        dest = os.path.join(exp_root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(src, "rb") as fi, open(dest, "wb") as fo:
            fo.write(fi.read())
    os.makedirs(os.path.join(exp_root, "protocol"), exist_ok=True)
    with open(os.path.join(exp_root, p["snapshot"]), "wb") as fh:
        fh.write(p["snapshot_bytes"])
    protocol = os.path.join(exp_root, "protocol", "protocol.yaml")
    with open(protocol, "w", encoding="utf-8") as fh:
        fh.write(p["protocol_text"])
    return protocol
