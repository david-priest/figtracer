"""Load the project registry + lightweight YAML frontmatter helpers.

Configuration is layered so the tool is shareable (no machine-specific paths baked in):

  1. user config   ~/.config/labkit/config.yaml   (per-machine: vault_root, optional data_root,
                                                    optional projects_file)  — written by `figtracer init`
  2. env overrides  LABKIT_CONFIG, LABKIT_VAULT_ROOT
  3. project registry  projects.yaml  (--config arg > a folder-local figtracer-projects.yaml
                                       > user-config 'projects_file'
                                       > ~/.config/labkit/projects.yaml > bundled config/projects.yaml)

A folder-local registry is a `figtracer-projects.yaml` in the working directory or any folder
above it, found the way git finds `.git`. It describes the folder it sits in, so its relative
paths (`vault_root`, each project's `data_root`, `templates_dir`) are read against that folder,
and its own `vault_root` wins over the user config and LABKIT_VAULT_ROOT. `figtracer demo`
writes one; it is also how a project keeps its registry beside its data instead of in
~/.config.

`templates_dir` ships *with the package* (no config needed). Existing setups that put `vault_root`
straight in their bundled `projects.yaml` still work (it's the last fallback).
"""
from __future__ import annotations

import os
import re
import sys

import yaml

_PKG_ROOT = os.path.dirname(__file__)
_BUNDLED_PROJECTS = os.path.join(_PKG_ROOT, "config", "projects.yaml")
_BUNDLED_EXAMPLE = os.path.join(_PKG_ROOT, "config", "projects.example.yaml")
_BUNDLED_TEMPLATES = os.path.join(_PKG_ROOT, "templates")

LOCAL_REGISTRY = "figtracer-projects.yaml"

_USER_CONFIG = os.path.expanduser(os.environ.get("LABKIT_CONFIG") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or "~/.config",
    "labkit", "config.yaml",
))


def user_config() -> dict:
    """The per-machine user config (or {} if not set up yet)."""
    if os.path.exists(_USER_CONFIG):
        with open(_USER_CONFIG) as fh:
            return yaml.safe_load(fh) or {}
    return {}


def find_local_registry(start: str | None = None) -> str | None:
    """The nearest `figtracer-projects.yaml` at or above `start` (default: the working
    directory), or None."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        candidate = os.path.join(d, LOCAL_REGISTRY)
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _against(base: str, value: str) -> str:
    """`value` with `~` expanded, read against `base` when it is relative."""
    value = os.path.expanduser(str(value))
    return value if os.path.isabs(value) else os.path.normpath(os.path.join(base, value))


NO_REGISTRY = (
    "figtracer: no project registry found. figtracer finds experiments through a registry "
    "that says where notes and data live. Either:\n"
    "  - run `figtracer init --vault-root <notes folder>` once per machine, then add your "
    "projects to the projects.yaml it seeds; or\n"
    f"  - put a {LOCAL_REGISTRY} in this folder or a parent (`figtracer demo` writes one "
    "you can copy).")


def load(path: str | None = None) -> dict:
    """Resolve and load the project registry, with vault_root + templates_dir filled in."""
    uc = user_config()
    local = None if path else find_local_registry()
    candidates = [
        path,                                                            # explicit --config
        local,                                                          # folder-local registry
        uc.get("projects_file"),                                        # user-config pointer
        os.path.join(os.path.dirname(_USER_CONFIG), "projects.yaml"),   # alongside user config
        _BUNDLED_PROJECTS,                                              # bundled fallback (single-user)
    ]
    candidates = [os.path.expanduser(p) for p in candidates if p]
    proj_path = next((p for p in candidates if os.path.exists(p)), None)
    if proj_path is None:
        raise SystemExit(NO_REGISTRY)
    with open(proj_path) as fh:
        cfg = yaml.safe_load(fh) or {}

    if os.path.basename(proj_path) == LOCAL_REGISTRY:
        # A folder-local registry, found or passed, describes the folder it sits in.
        base = os.path.dirname(os.path.abspath(proj_path))
        if cfg.get("vault_root"):
            cfg["vault_root"] = _against(base, cfg["vault_root"])
        if cfg.get("templates_dir"):
            cfg["templates_dir"] = _against(base, cfg["templates_dir"])
        for proj in (cfg.get("projects") or {}).values():
            if isinstance(proj, dict) and proj.get("data_root"):
                proj["data_root"] = _against(base, proj["data_root"])
        vault = cfg.get("vault_root") or os.environ.get("LABKIT_VAULT_ROOT") or uc.get("vault_root")
    else:
        vault = os.environ.get("LABKIT_VAULT_ROOT") or uc.get("vault_root") or cfg.get("vault_root")
    if not vault:
        raise SystemExit("figtracer: no vault_root configured. Run `figtracer init --vault-root "
                         "<notes folder>` (or set LABKIT_VAULT_ROOT, or put vault_root in your "
                         "projects.yaml).")
    cfg["vault_root"] = os.path.expanduser(vault)
    cfg["templates_dir"] = os.path.expanduser(cfg.get("templates_dir") or _BUNDLED_TEMPLATES)
    for proj in (cfg.get("projects") or {}).values():
        for key in ("data_root", "dashboard"):
            if isinstance(proj, dict) and proj.get(key):
                proj[key] = os.path.expanduser(str(proj[key]))
    if uc.get("data_root"):
        cfg.setdefault("_data_root_base", os.path.expanduser(uc["data_root"]))
    cfg["_registry_path"] = proj_path
    return cfg


def project(name: str, cfg: dict | None = None) -> dict:
    cfg = cfg or load()
    projs = cfg.get("projects", {})
    if name not in projs:
        raise KeyError(f"unknown project '{name}'; known: {list(projs)}")
    p = dict(projs[name])
    p["_name"] = name
    p["_vault_root"] = cfg["vault_root"]
    p["_templates_dir"] = cfg.get("templates_dir")
    return p


def note_dirs(proj: dict, vault_root: str | None = None) -> list[str]:
    """Every directory a project keeps experiment notes in, as absolute paths.

    `vault_dir` accepts a **string or a list of strings**. Notes do not have to sit
    under one "Experiments" folder: a project may legitimately keep per-run notes in
    `Experiments/` and, say, cross-dataset comparison notes in `Dataset comparisons/`,
    and `figsync` / `sync` / Mission Control should see both. Before this, a note filed
    anywhere but the single `vault_dir` was invisible to every one of them — the note
    existed, figures were placed into it, and `drift` reported nothing.

    The FIRST entry is the primary: `labkit new` scaffolds there.
    """
    root = vault_root or proj.get("_vault_root") or ""
    v = proj.get("vault_dir")
    vs = [v] if isinstance(v, str) else list(v or [])
    return [os.path.normpath(os.path.join(root, os.path.expanduser(str(x)))) for x in vs]


def objects_lockfile(data_dir: str) -> str:
    """Path to an experiment's object registry lockfile (``figtracer-objects.yml``)."""
    return os.path.join(os.path.expanduser(data_dir), "figtracer-objects.yml")


_FM = re.compile(r"^---\n(.*?)\n---", re.DOTALL)
_reported: set[str] = set()


def _skipped(md_path: str, why: str) -> dict:
    """{} for a note whose properties cannot be read, after naming it once on stderr."""
    if md_path not in _reported:
        _reported.add(md_path)
        print(f"figtracer: skipped the properties of {md_path}: {why}", file=sys.stderr)
    return {}


def read_frontmatter(md_path: str) -> dict:
    """Parse a note's YAML frontmatter. Returns {} if there is none, and {} with a message on
    stderr if it is not a YAML mapping, so that one such note does not stop a command."""
    try:
        with open(md_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}
    except UnicodeDecodeError:
        return _skipped(md_path, "the note is not UTF-8")
    m = _FM.match(text)
    if not m:
        return {}
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return _skipped(md_path, "its first --- block is not valid YAML")
    return fm if isinstance(fm, dict) else _skipped(md_path, "its first --- block is not a list of `key: value` lines")
