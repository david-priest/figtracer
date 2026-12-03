"""The public snapshot leaves out `dev/`, so a published Markdown or workflow file that names
a file there points a reader at nothing. The changelog named `dev/publish.sh`."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
DEV_PATH = re.compile(r"(?<![\w/.-])dev/[\w.-]+")


def test_published_text_names_no_file_under_dev():
    if not (ROOT / "dev" / "public_manifest.py").is_file():
        pytest.skip("a public snapshot: dev/ is not here to check against")
    sys.path.insert(0, str(ROOT / "dev"))
    try:
        from public_manifest import is_excluded, load_excludes
    finally:
        sys.path.pop(0)
    patterns = load_excludes(ROOT / "dev" / "public-excludes.txt")
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.splitlines()
    found = []
    for rel in tracked:
        if not rel.endswith((".md", ".yml", ".yaml")) or is_excluded(rel, patterns):
            continue
        for n, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
            found += [f"{rel}:{n} names {m}" for m in DEV_PATH.findall(line)]
    assert not found, "\n".join(found)
