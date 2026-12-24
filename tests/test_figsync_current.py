"""figsync sync leaves an attachment alone when it is already newer than its render.

Every sync used to re-rasterise every placed figure — 33 pdftoppm runs at 300 dpi on
one experiment — and rewrite every PNG, so the Drive client re-uploaded all of them
each time. Renders are PNGs here so no pdftoppm is needed.
"""
import errno
import json
import os
import shutil
import time

import pytest
from PIL import Image

from figtools.register import register_figure
from figtracer import figsync


def _setup(tmp_path, titles=("fig_a", "fig_b")):
    out = tmp_path / "exp" / "outputs" / "2026-09-02_exp"
    out.mkdir(parents=True)
    lines = []
    for t in titles:
        p = out / f"2026-09-02_10.00.00_{t}.png"
        p.write_bytes(b"\x89PNG" + b"x" * 100)
        lines.append(json.dumps({"title": t, "rel_path": f"2026-09-02_exp/{p.name}",
                                 "embed": True, "saved_at": "2026-09-02T10:00:00+09:00",
                                 "channel": "note"}))
    (tmp_path / "exp" / "outputs" / "MANIFEST.jsonl").write_text("\n".join(lines) + "\n")
    note_dir = tmp_path / "vault" / "EXP"
    note_dir.mkdir(parents=True)
    note = note_dir / "EXP.md"
    note.write_text("".join(f"![[EXP_{t}.png]]\n" for t in titles) + "\n# Log\n")
    figs = figsync.resolve_figures(str(tmp_path / "exp"), walk_up=False)
    return figs, str(note_dir), str(note_dir / "attachments"), [str(note)]


def _sync(figs, note_dir, attach, notes, **kw):
    return figsync.materialize(figs, "EXP", note_dir, attach, notes, execute=True, **kw)


def test_second_sync_skips_figures_whose_attachment_is_newer(tmp_path):
    figs, note_dir, attach, notes = _setup(tmp_path)
    first = _sync(figs, note_dir, attach, notes)
    assert first["synced"] == ["fig_a", "fig_b"] and first["current"] == []
    mtimes = {t: os.path.getmtime(os.path.join(attach, f"EXP_{t}.png")) for t in ("fig_a", "fig_b")}

    second = _sync(figs, note_dir, attach, notes)
    assert second["synced"] == [] and second["current"] == ["fig_a", "fig_b"]
    for t, m in mtimes.items():
        assert os.path.getmtime(os.path.join(attach, f"EXP_{t}.png")) == m
    # provenance still lists every materialised figure, current ones included
    prov = open(second["provenance"], encoding="utf-8").read()
    assert "EXP_fig_a.png" in prov and "EXP_fig_b.png" in prov


def test_a_newer_render_is_picked_up(tmp_path):
    figs, note_dir, attach, notes = _setup(tmp_path)
    _sync(figs, note_dir, attach, notes)
    future = time.time() + 60
    os.utime(figs["fig_b"]["_path"], (future, future))
    r = _sync(figs, note_dir, attach, notes)
    assert r["synced"] == ["fig_b"] and r["current"] == ["fig_a"]


def test_force_redoes_everything(tmp_path):
    figs, note_dir, attach, notes = _setup(tmp_path)
    _sync(figs, note_dir, attach, notes)
    r = _sync(figs, note_dir, attach, notes, force=True)
    assert r["synced"] == ["fig_a", "fig_b"] and r["current"] == []


def test_dry_run_reports_current_without_writing(tmp_path):
    figs, note_dir, attach, notes = _setup(tmp_path)
    _sync(figs, note_dir, attach, notes)
    future = time.time() + 60
    os.utime(figs["fig_a"]["_path"], (future, future))
    r = figsync.materialize(figs, "EXP", note_dir, attach, notes, execute=False)
    assert r["synced"] == ["fig_a"] and r["current"] == ["fig_b"]
    assert os.path.getmtime(os.path.join(attach, "EXP_fig_a.png")) < future


def test_drift_truncates_a_wall_of_unplaced_titles(tmp_path, capsys):
    n = figsync.UNPLACED_SHOWN + 5
    figs, _, attach, notes = _setup(tmp_path, titles=tuple(f"loop_{i:03d}" for i in range(n)))
    # nothing placed: rewrite the note without embeds
    open(notes[0], "w").write("# Log\n")
    figsync.cmd_drift(figs, "EXP", notes, set(), attach)
    out = capsys.readouterr().out
    assert out.count("UNPLACED  loop_") == figsync.UNPLACED_SHOWN
    assert "and 5 more (pass --all to list them)" in out
    figsync.cmd_drift(figs, "EXP", notes, set(), attach, show_all=True)
    assert capsys.readouterr().out.count("UNPLACED  loop_") == n


def test_drift_reports_an_attachment_older_than_the_newest_render_as_stale(tmp_path, capsys):
    """The gap the figsync design note recorded: drift said ok while the note showed a clustering one run
    out of date. The attachment exists, so it is not NOT MATERIALISED; it is older than
    the render sync would now write, so it is STALE."""
    figs, note_dir, attach, notes = _setup(tmp_path)
    _sync(figs, note_dir, attach, notes)
    figsync.cmd_drift(figs, "EXP", notes, set(), attach)
    out = capsys.readouterr().out
    assert out.count("[ok]") == 2 and "0 STALE" in out
    future = time.time() + 60
    os.utime(figs["fig_b"]["_path"], (future, future))
    figsync.cmd_drift(figs, "EXP", notes, set(), attach)
    out = capsys.readouterr().out
    assert "[STALE" in out and "fig_b" in out.split("[STALE")[1].split("\n")[0]
    assert "1 STALE (run sync)" in out and out.count("[ok]") == 1


def test_place_with_an_ambiguous_note_says_what_to_pass(tmp_path, capsys):
    figs, note_dir, attach, notes = _setup(tmp_path)
    (tmp_path / "vault" / "EXP" / "EXP panel.md").write_text("\n")
    notes = notes + [str(tmp_path / "vault" / "EXP" / "EXP panel.md")]
    import types
    args = types.SimpleNamespace(title="fig_a", note="EXP", width=720, link_style="obsidian",
                                 caption=None, yes=False)
    rc = figsync.cmd_place(args, "EXP", None, figs, notes)
    err = capsys.readouterr().err
    assert rc == 2 and "matched 2" in err and "Pass the full basename" in err


# ── which render an attachment was made from ─────────────────────────────────
# "Current" was the attachment's file being newer than the render's. A replacement whose file is
# older, a render that lands while sync is writing the one before it, and an attachment whose
# writing was cut short all passed that test, and drift said ok while the note showed the wrong
# picture. Real PNGs from here on, since the record sits in the PNG.

BLUE, RED = (0, 0, 255), (255, 0, 0)


def _picture(path, colour, hours_ago=0):
    Image.new("RGB", (60, 60), colour).save(path)
    when = time.time() - 3600 * hours_ago
    os.utime(path, (when, when))
    return str(path)


def _noted(tmp_path, *titles):
    """An experiment EXP with a note that embeds TITLES, and nothing rendered yet."""
    note_dir = tmp_path / "vault" / "EXP"
    note_dir.mkdir(parents=True)
    note = note_dir / "EXP.md"
    note.write_text("".join(f"![[EXP_{t}.png]]\n" for t in titles) + "\n# Log\n")
    return tmp_path / "exp", (str(note_dir), str(note_dir / "attachments"), [str(note)])


def _save(root, title, colour, saved_at):
    """A render of TITLE and its MANIFEST line, as a saver leaves them."""
    rel = f"exp/{saved_at.replace(':', '.')}_{title}.png"
    (root / "outputs" / "exp").mkdir(parents=True, exist_ok=True)
    path = _picture(root / "outputs" / rel, colour)
    with open(root / "outputs" / "MANIFEST.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"title": title, "rel_path": rel, "embed": True, "saved_at": saved_at}) + "\n")
    return path


def _figs(root):
    return figsync.resolve_figures(str(root), walk_up=False)


def _shown(attach, title):
    with Image.open(os.path.join(attach, f"EXP_{title}.png")) as im:
        im.load()
        return im.convert("RGB").getpixel((30, 30))


def _stale(root, attach, notes):
    return figsync.placement_status(_figs(root), "EXP", notes, attach)["stale"]


@pytest.mark.parametrize("recorded", [True, False])
def test_a_replacement_figure_older_than_the_attachment_reaches_the_note(tmp_path, capsys, recorded):
    root, (note_dir, attach, notes) = _noted(tmp_path, "scheme")
    first = _picture(tmp_path / "schemeA.png", BLUE, hours_ago=3)
    register_figure(first, title="scheme", outputs=str(root / "outputs"))
    _sync(_figs(root), note_dir, attach, notes)
    if not recorded:                     # as an attachment written before there were records
        shutil.copyfile(first, os.path.join(attach, "EXP_scheme.png"))
    time.sleep(1.1)                      # a MANIFEST time has whole seconds
    register_figure(_picture(tmp_path / "schemeB.png", RED, hours_ago=5), title="scheme",
                    outputs=str(root / "outputs"))
    figsync.cmd_drift(_figs(root), "EXP", notes, set(), attach)
    assert "[STALE" in capsys.readouterr().out
    assert _sync(_figs(root), note_dir, attach, notes)["synced"] == ["scheme"]
    assert _shown(attach, "scheme") == RED
    assert _stale(root, attach, notes) == []


def test_renders_that_land_during_a_sync_are_picked_up_by_the_next(tmp_path, monkeypatch):
    titles = ["fig_a", "fig_b", "fig_c"]
    root, (note_dir, attach, notes) = _noted(tmp_path, *titles)
    for t in titles:
        _save(root, t, BLUE, "2026-01-02T10:00:00")
    figs, real = _figs(root), figsync._rasterize

    def rasterize(src, dst, dpi=300):
        if _figs(root)["fig_a"]["saved_at"] == "2026-01-02T10:00:00":
            for t in titles:
                _save(root, t, RED, "2026-01-02T11:00:00")
        real(src, dst, dpi)
    monkeypatch.setattr(figsync, "_rasterize", rasterize)
    _sync(figs, note_dir, attach, notes)
    assert _stale(root, attach, notes) == titles
    assert _sync(_figs(root), note_dir, attach, notes)["synced"] == titles
    assert [_shown(attach, t) for t in titles] == [RED] * 3
    assert _sync(_figs(root), note_dir, attach, notes)["current"] == titles


@pytest.mark.parametrize("how", ["disk full", "stopped", "no error reported"])
def test_a_rasterisation_cut_short_leaves_the_old_picture(tmp_path, monkeypatch, how):
    root, (note_dir, attach, notes) = _noted(tmp_path, "fig_a")
    _save(root, "fig_a", BLUE, "2026-01-02T10:00:00")
    _sync(_figs(root), note_dir, attach, notes)
    _save(root, "fig_a", RED, "2026-01-02T11:00:00")

    def cut_short(src, dst, dpi=300):
        with open(src, "rb") as fh, open(dst, "wb") as out:
            out.write(fh.read()[:100])
        if how == "disk full":
            raise OSError(errno.ENOSPC, "No space left on device")
        if how == "stopped":
            raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(figsync, "_rasterize", cut_short)
        if how == "stopped":
            with pytest.raises(KeyboardInterrupt):
                _sync(_figs(root), note_dir, attach, notes)
        else:
            assert [t for t, _ in _sync(_figs(root), note_dir, attach, notes)["failed"]] == ["fig_a"]
    assert _shown(attach, "fig_a") == BLUE and os.listdir(attach) == ["EXP_fig_a.png"]
    assert _stale(root, attach, notes) == ["fig_a"]
    assert _sync(_figs(root), note_dir, attach, notes)["synced"] == ["fig_a"]
    assert _shown(attach, "fig_a") == RED


def test_an_attachment_without_a_record_is_judged_by_the_times_and_left_alone(tmp_path):
    root, (note_dir, attach, notes) = _noted(tmp_path, "fig_a")
    render = _save(root, "fig_a", BLUE, "2026-01-02T10:00:00")
    os.makedirs(attach)
    old = os.path.join(attach, "EXP_fig_a.png")
    shutil.copyfile(render, old)
    before = open(old, "rb").read()
    assert _sync(_figs(root), note_dir, attach, notes)["current"] == ["fig_a"]
    assert open(old, "rb").read() == before
    _sync(_figs(root), note_dir, attach, notes, force=True)
    with Image.open(old) as im:
        assert json.loads(im.info["figtracer"]) == {
            "rel_path": _figs(root)["fig_a"]["rel_path"], "saved_at": "2026-01-02T10:00:00", "dpi": 300}
    assert _shown(attach, "fig_a") == BLUE


def test_a_render_written_again_in_place_is_picked_up(tmp_path):
    root, (note_dir, attach, notes) = _noted(tmp_path, "fig_a")
    render = _save(root, "fig_a", BLUE, "2026-01-02T10:00:00")
    _sync(_figs(root), note_dir, attach, notes)
    _picture(render, RED, hours_ago=-1)
    assert _stale(root, attach, notes) == ["fig_a"]
    _sync(_figs(root), note_dir, attach, notes)
    assert _shown(attach, "fig_a") == RED
