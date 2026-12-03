"""`figtracer new --protocol-from <entry>`: the protocol starts as a copy of a library entry.

The library is built in tmp_path the way `protokit library` writes one: `index.json`, the flat
`protocols/<entry>.protocol.yaml` copies and a `bundles/<entry>/<hash>/` folder per version.
Every value is synthetic.
"""
import hashlib
import json
import os

import pytest
import yaml

from labkit import scaffold

SOURCE = """\
meta:
  experiment_id: LIB1   # the source run's id
  schema_version: 4
value_changes:
  "spin 300 g / 5 min / 4c": "the source's reason against its own predecessor"
value_removals: {{}}
protocol_baseline:
  path: protocol/baselines/approved.yaml
  sha256: "{digest}"
output_delivery:
  assets: [analysis/colours.csv]
execution_plan:
  sections:
  - title: Day 0
    rows:
    - {{id: spin, shared: "spin 300 g for 5 min at 4 C"}}
"""


def _library(tmp_path, source=None, flat_only=False):
    lib = tmp_path / "library"
    bundle = lib / "bundles" / "LIB1" / ("0" * 64)
    (bundle / "protocol" / "baselines").mkdir(parents=True)
    (bundle / "analysis").mkdir()
    baseline = b"execution_plan: {}\n"
    (bundle / "protocol" / "baselines" / "approved.yaml").write_bytes(baseline)
    (bundle / "analysis" / "colours.csv").write_text("condition,colour\ntreated,#000000\n")
    # The previous run's outputs: in the bundle, never copied into a new run.
    for name in ("LIB1 protocol.xlsx", "protocol.shadow.md", "delivery.manifest.json",
                 "review.receipt.json", "LIB1 run overview.md"):
        (bundle / "protocol" / name).write_text("previous run\n")
    text = source if source is not None else SOURCE.format(digest=hashlib.sha256(baseline).hexdigest())
    (bundle / "protocol" / "protocol.yaml").write_text(text, encoding="utf-8")
    (lib / "protocols").mkdir()
    (lib / "protocols" / "LIB1.protocol.yaml").write_text(text, encoding="utf-8")
    entry = {"name": "LIB1", "id": "LIB1", "from": str(tmp_path / "projects"),
             "source": "P1/Experiments/LIB1/protocol/protocol.yaml",
             "file": "protocols/LIB1.protocol.yaml"}
    if not flat_only:
        entry.update(bundle=f"bundles/LIB1/{'0' * 64}",
                     bundle_protocol=f"bundles/LIB1/{'0' * 64}/protocol/protocol.yaml")
    other = {"name": "LIB2", "id": "LIB2", "file": "protocols/LIB2.protocol.yaml"}
    (lib / "index.json").write_text(json.dumps({"sources": [], "entries": [entry, other]}))
    return lib, text


def _new(tmp_path, lib, exp_id="DEMO-next", **kw):
    cfg = {"vault_root": str(tmp_path / "vault"),
           "templates_dir": os.path.join(os.path.dirname(scaffold.__file__), "templates"),
           "projects": {"DEMO": {"vault_dir": "Experiments", "data_root": str(tmp_path / "data"),
                                 "default_platform": "CyTOF", "template": "wetlab_experiment",
                                 "dashboard": "DEMO/Mission Control.md"}}}
    kw.setdefault("protocol_from", "LIB1")
    kw.setdefault("protocol_library", str(lib))
    return scaffold.new("DEMO", "Next run", cfg=cfg, stamp="2026-09-07", exp_id=exp_id, **kw)


def test_the_bundle_inputs_are_copied_and_its_outputs_are_not(tmp_path):
    lib, text = _library(tmp_path)
    res = _new(tmp_path, lib)
    root = tmp_path / "data" / "DEMO-next"
    assert res["protocol"] == str(root / "protocol" / "protocol.yaml")
    assert res["protocol_from"] == "LIB1"
    assert (root / "protocol" / "baselines" / "approved.yaml").read_bytes() == b"execution_plan: {}\n"
    assert (root / "analysis" / "colours.csv").is_file()
    assert sorted(os.listdir(root / "protocol")) == [
        "LIB1 (library copy, 2026-09-07).yaml.bak", "baselines", "protocol.yaml"]


def test_the_snapshot_is_verbatim_and_carry_forward_from_names_it(tmp_path):
    lib, text = _library(tmp_path)
    _new(tmp_path, lib)
    root = tmp_path / "data" / "DEMO-next"
    snapshot = root / "protocol" / "LIB1 (library copy, 2026-09-07).yaml.bak"
    assert snapshot.read_text(encoding="utf-8") == text
    cfg = yaml.safe_load((root / "protocol" / "protocol.yaml").read_text(encoding="utf-8"))
    assert cfg["carry_forward_from"] == {
        "library": "LIB1", "snapshot": "protocol/LIB1 (library copy, 2026-09-07).yaml.bak",
        "sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest()}
    assert cfg["meta"] == {"experiment_id": "DEMO-next", "schema_version": 4}
    # The source's reasons against its own predecessor stay in the snapshot only.
    assert "value_changes" not in cfg and "value_removals" not in cfg
    assert "value_changes" in yaml.safe_load(text)
    assert cfg["execution_plan"] == yaml.safe_load(text)["execution_plan"]
    body = (root / "protocol" / "protocol.yaml").read_text(encoding="utf-8")
    assert "experiment_id: \"DEMO-next\"   # the source run's id" in body


def test_a_copy_of_a_copy_carries_one_carry_forward_from(tmp_path):
    lib, _ = _library(tmp_path)
    _new(tmp_path, lib, exp_id="DEMO-first")
    first = (tmp_path / "data" / "DEMO-first" / "protocol" / "protocol.yaml").read_text(encoding="utf-8")
    # Deposited back as a flat entry, without the baseline and asset it has no bundle for.
    lib2 = tmp_path / "lib2"
    (lib2 / "protocols").mkdir(parents=True)
    (lib2 / "protocols" / "LIB1.protocol.yaml").write_text(
        first.split("protocol_baseline:")[0] + first[first.index("execution_plan:"):], encoding="utf-8")
    (lib2 / "index.json").write_text(json.dumps(
        {"entries": [{"name": "LIB1", "file": "protocols/LIB1.protocol.yaml"}]}))
    _new(tmp_path, lib2, exp_id="DEMO-second", protocol_library=str(lib2))
    second = (tmp_path / "data" / "DEMO-second" / "protocol" / "protocol.yaml").read_text(encoding="utf-8")
    assert second.count("carry_forward_from:") == 1
    assert second.count("# Written by figtracer new --protocol-from") == 1
    assert yaml.safe_load(second)["meta"]["experiment_id"] == "DEMO-second"


@pytest.mark.parametrize("kw, match", [
    ({"protocol_from": "LIB9"}, "no entry 'LIB9'.*LIB1, LIB2"),
    ({"protocol_from": "../LIB1"}, "not a library entry name"),
    ({"protocol_library": None}, "set protocol_library in"),
    ({"existing_data": "/nonexistent"}, "cannot be combined with --data-dir"),
])
def test_refusals_come_before_anything_is_created(tmp_path, kw, match):
    lib, _ = _library(tmp_path)
    with pytest.raises(ValueError, match=match):
        _new(tmp_path, lib, **kw)
    assert not (tmp_path / "data").exists()
    assert not (tmp_path / "vault" / "Experiments" / "DEMO-next").exists()


def test_a_bundle_missing_its_baseline_is_refused_before_anything_is_created(tmp_path):
    lib, _ = _library(tmp_path)
    os.remove(lib / "bundles" / "LIB1" / ("0" * 64) / "protocol" / "baselines" / "approved.yaml")
    with pytest.raises(ValueError, match="protocol_baseline.path is missing from the library bundle"):
        _new(tmp_path, lib)
    assert not (tmp_path / "data").exists()


def test_an_entry_without_a_bundle_copies_the_flat_protocol(tmp_path):
    plain = "meta:\n  experiment_id: LIB1\nexecution_plan: {}\n"
    lib, _ = _library(tmp_path, source=plain, flat_only=True)
    _new(tmp_path, lib)
    cfg = yaml.safe_load((tmp_path / "data" / "DEMO-next" / "protocol" / "protocol.yaml").read_text())
    assert cfg["meta"]["experiment_id"] == "DEMO-next" and cfg["carry_forward_from"]["library"] == "LIB1"


def test_an_entry_without_a_bundle_cannot_bring_its_baseline(tmp_path):
    lib, _ = _library(tmp_path, flat_only=True)
    with pytest.raises(ValueError, match="has no bundle, so its protocol_baseline.path"):
        _new(tmp_path, lib)


def test_cli_reads_the_library_from_the_user_config(tmp_path, monkeypatch, capsys):
    from labkit import cli
    lib, _ = _library(tmp_path)
    cfg = {"vault_root": str(tmp_path / "vault"),
           "templates_dir": os.path.join(os.path.dirname(scaffold.__file__), "templates"),
           "projects": {"DEMO": {"vault_dir": "Experiments", "data_root": str(tmp_path / "data"),
                                 "template": "wetlab_experiment",
                                 "dashboard": "DEMO/Mission Control.md"}}}
    monkeypatch.setattr(scaffold.config, "load", lambda path=None: cfg)
    user = tmp_path / "user-config.yaml"
    user.write_text(f"vault_root: /unused\nprotocol_library: {lib}\n")
    monkeypatch.setattr(scaffold.config, "_USER_CONFIG", str(user))
    rc = cli.main(["new", "Next run", "--project", "DEMO", "--id", "DEMO-next", "--config",
                   "unused.yaml", "--stamp", "2026-09-07", "--protocol-from", "LIB1"])
    assert rc == 0
    res = json.loads(capsys.readouterr().out)
    assert res["protocol_from"] == "LIB1" and os.path.isfile(res["protocol"])


def test_a_plain_scaffold_has_no_protocol_keys(tmp_path):
    lib, _ = _library(tmp_path)
    res = _new(tmp_path, lib, protocol_from=None, protocol_library=None)
    assert "protocol" not in res and "protocol_from" not in res
    assert os.listdir(tmp_path / "data" / "DEMO-next" / "protocol") == []
