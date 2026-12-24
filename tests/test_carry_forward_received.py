"""A new experiment note receives one predecessor's `### Carry-forward to the next run`.

Every experiment is scaffolded into tmp_path with the shipped wet-lab template; every value is
synthetic.
"""
import json
import os

from labkit import scaffold
from figtracer import notecheck

FLAGS = """\
**Method**
- **Spin at 300 x g for 5 min, not 400 x g.** Two of 6 pellets were lost at 400 x g.
    - Applies to the wash before the stain too.
- Count D1 and D2 separately next run.
"""


def _cfg(tmp_path):
    return {"vault_root": str(tmp_path / "vault"),
            "templates_dir": os.path.join(os.path.dirname(scaffold.__file__), "templates"),
            "projects": {name: {"vault_dir": f"{name}/Experiments",
                                "data_root": str(tmp_path / "data" / name),
                                "default_platform": "CyTOF", "template": "wetlab_experiment",
                                "dashboard": f"{name}/Mission Control.md"}
                         for name in ("DEMO", "OTHER")}}


def _new(tmp_path, exp_id, stamp, project="DEMO", flags=None, **kw):
    res = scaffold.new(project, "A run", cfg=_cfg(tmp_path), stamp=stamp, exp_id=exp_id, **kw)
    if flags is not None:
        text = open(res["note"], encoding="utf-8").read()
        # Into the note's own section, below any block it received.
        on = text.index("<!-- notecheck:on -->", text.index("### Carry-forward to the next run"))
        text = text[:on] + flags + "\n" + text[on:]
        with open(res["note"], "w", encoding="utf-8") as fh:
            fh.write(text)
    return res


def _received(note):
    text = open(note, encoding="utf-8").read()
    start = text.index("### Carry-forward received")
    return text[start:text.index("### Carry-forward to the next run")]


def test_the_newest_earlier_experiment_of_the_project_is_received(tmp_path):
    _new(tmp_path, "DEMO-a", "2026-09-01", flags="- An old flag from the first run.\n")
    _new(tmp_path, "DEMO-b", "2026-09-03", flags=FLAGS)
    _new(tmp_path, "OTHER-x", "2026-09-05", project="OTHER", flags="- Another project's flag.\n")
    res = _new(tmp_path, "DEMO-c", "2026-09-07")
    assert res["carry_forward_received"].endswith("DEMO-b.md")
    block = _received(res["note"])
    assert "From [[DEMO-b#Carry-forward to the next run]]" in block
    assert FLAGS.rstrip() in block                       # verbatim, nesting kept
    assert "old flag" not in block and "Another project" not in block
    # The template's placeholder lines appear once in the note, in its own section.
    text = open(res["note"], encoding="utf-8").read()
    assert text.count("_Flags the next run must act on") == 1
    assert block.index("<!-- notecheck:off -->") < block.index("**Method**") < block.index("<!-- notecheck:on -->")


def test_without_a_lock_the_rest_of_the_experiment_is_made(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    _new(tmp_path, "DEMO-a", "2026-09-01", flags=FLAGS)
    (tmp_path / "not a folder").write_text("", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "not a folder"))
    res = _new(tmp_path, "DEMO-b", "2026-09-07")
    assert "carry_forward_received" not in res and os.path.isfile(res["analysis_qmd"])
    assert "the carry-forward was not received: " in capsys.readouterr().err


def test_its_numbers_are_not_checked(tmp_path):
    _new(tmp_path, "DEMO-a", "2026-09-01", flags=FLAGS)
    res = _new(tmp_path, "DEMO-b", "2026-09-07")
    findings, suppressed = notecheck.check_note(res["note"], notecheck.Corpus())
    assert findings == []
    assert {"300", "400", "6"} <= {s["value"] for s in suppressed}


def test_nothing_is_added_without_an_earlier_flag(tmp_path):
    res = _new(tmp_path, "DEMO-a", "2026-09-01")
    assert "carry_forward_received" not in res
    _new(tmp_path, "DEMO-b", "2026-09-03")                 # placeholders only
    res = _new(tmp_path, "DEMO-c", "2026-09-07")
    assert "carry_forward_received" not in res
    assert "### Carry-forward received" not in open(res["note"], encoding="utf-8").read()


def test_a_later_experiment_is_not_a_predecessor(tmp_path):
    _new(tmp_path, "DEMO-z", "2026-09-30", flags=FLAGS)
    res = _new(tmp_path, "DEMO-a", "2026-09-01")
    assert "carry_forward_received" not in res


def test_with_protocol_from_the_source_experiment_is_received(tmp_path):
    """The source protocol's experiment wins over the project's newest, and a run's protocol
    under runs/ belongs to its experiment."""
    src = _new(tmp_path, "OTHER-src", "2026-09-01", project="OTHER", flags=FLAGS)
    _new(tmp_path, "DEMO-new", "2026-09-05", flags="- The newest DEMO flag.\n")
    root = os.path.dirname(src["data_dir"])
    run_protocol = os.path.join(root, "runs", "R1", "protocol", "protocol.yaml")
    os.makedirs(os.path.dirname(run_protocol))
    with open(run_protocol, "w") as fh:
        fh.write("meta: {experiment_id: R1}\nexecution_plan: {}\n")
    lib = tmp_path / "library"
    (lib / "protocols").mkdir(parents=True)
    (lib / "protocols" / "R1.protocol.yaml").write_text(open(run_protocol).read())
    (lib / "index.json").write_text(json.dumps({"entries": [{
        "name": "R1", "file": "protocols/R1.protocol.yaml", "from": str(tmp_path / "data"),
        "source": os.path.relpath(run_protocol, tmp_path / "data")}]}))
    res = _new(tmp_path, "DEMO-next", "2026-09-07", protocol_from="R1",
               protocol_library=str(lib))
    assert res["carry_forward_received"] == src["note"]
    assert "From [[OTHER-src#Carry-forward to the next run]]" in _received(res["note"])


def test_an_unregistered_source_falls_back_to_the_project(tmp_path):
    _new(tmp_path, "DEMO-a", "2026-09-01", flags=FLAGS)
    lib = tmp_path / "library"
    (lib / "protocols").mkdir(parents=True)
    (lib / "protocols" / "R1.protocol.yaml").write_text("execution_plan: {}\n")
    (lib / "index.json").write_text(json.dumps({"entries": [{
        "name": "R1", "file": "protocols/R1.protocol.yaml", "from": str(tmp_path / "elsewhere"),
        "source": "X/protocol/protocol.yaml"}]}))
    res = _new(tmp_path, "DEMO-b", "2026-09-07", protocol_from="R1", protocol_library=str(lib))
    assert res["carry_forward_received"].endswith("DEMO-a.md")
