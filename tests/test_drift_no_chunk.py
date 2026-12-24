"""figsync drift says NO CHUNK when nothing in the notebook saves a placed title any more.

MANIFEST is append-only, so after a chunk was deleted, switched off or given another title,
its last render stayed the newest of its title: the note kept showing it, with the old
values, and drift read [ok] with a summary of zeros."""
import json

import pytest

from figtracer import figsync
from labkit import config


def _chunk(label, body, *options, language="r"):
    return "\n".join([f"```{{{language}}}", f"#| label: {label}", *options, body, "```", ""])


FREQ = _chunk("cd4-freq", 'saveFig(p, w = 5, h = 4, title = "cd4_freq", embed = TRUE)')
OTHER = _chunk("umap", 'saveFig(p, w = 5, h = 4, title = "umap_by_group", embed = TRUE)')
TABLE = _chunk("tab-counts", 'saveTable(counts, title = "cd4_counts")')


@pytest.fixture
def drift(tmp_path, capsys, monkeypatch):
    """drift(notebooks) -> (exit status, output) for EXP01, whose note shows a figure cd4_freq
    and a table cd4_counts, saved by chunks cd4-freq and tab-counts of EXP01.qmd."""
    monkeypatch.setattr(config, "_USER_CONFIG", str(tmp_path / "config.yaml"))
    monkeypatch.delenv("LABKIT_VAULT_ROOT", raising=False)
    root, note_dir = tmp_path / "data" / "EXP01", tmp_path / "vault" / "Experiments" / "EXP01"
    for folder in (root / "analysis", root / "outputs", note_dir / "attachments"):
        folder.mkdir(parents=True)
    (root / ".here").write_text("")
    (root / "outputs" / "cd4_freq.png").write_bytes(b"\x89PNG")
    (note_dir / "attachments" / "EXP01_cd4_freq.png").write_bytes(b"\x89PNG")
    (root / "outputs" / "cd4_counts.csv").write_text("group,cells\ntreated,12\n")
    note = note_dir / "EXP01.md"
    text, _ = figsync._upsert_table("![[EXP01_cd4_freq.png]]\n", "EXP01", "cd4_counts",
                                    figsync._table_body(str(root / "outputs" / "cd4_counts.csv")))
    projects = tmp_path / "projects.yaml"
    projects.write_text(f"vault_root: {tmp_path / 'vault'}\nprojects:\n  SYN:\n    vault_dir: Experiments\n"
                        f"    data_root: {tmp_path / 'data'}\n")

    def run(notebooks, **entry):
        for old in (root / "analysis").glob("*.qmd"):
            old.unlink()
        for name, body in notebooks.items():
            (root / "analysis" / name).write_text(body)
        note.write_text(f"---\nexperiment_id: EXP01\nrole: hub\ndata_dir: {root}\n"
                        f"analysis_qmd: {root / 'analysis' / next(iter(notebooks))}\n---\n\n{text}")
        base = {"embed": True, "saved_at": "2026-01-02T10:00:00", "qmd_path": str(root / "analysis" / "EXP01.qmd")}
        rows = [{**base, "title": "cd4_freq", "rel_path": "cd4_freq.png", "chunk_label": "cd4-freq", **entry},
                {**base, "title": "cd4_counts", "rel_path": "cd4_counts.csv", "kind": "table",
                 "chunk_label": "tab-counts", **entry}]
        (root / "outputs" / "MANIFEST.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        rc = figsync.main(["drift", "--exp", "EXP01", "--config", str(projects)])
        return rc, capsys.readouterr().out
    return run


def test_a_figure_and_a_table_whose_chunks_are_there_are_ok(drift):
    rc, out = drift({"EXP01.qmd": FREQ + TABLE})
    assert rc == 0 and out.count("[ok]") == 2 and "0 with no chunk now" in out


def test_a_deleted_chunk_is_named_and_counted(drift):
    rc, out = drift({"EXP01.qmd": OTHER})
    assert "[NO CHUNK (last saved by cd4-freq, not in EXP01.qmd now)]  cd4_freq" in out
    assert "[NO CHUNK (last saved by tab-counts, not in EXP01.qmd now)]  cd4_counts" in out
    assert "2 with no chunk now" in out and "[ok]" not in out
    assert rc == 0


@pytest.mark.parametrize("chunk, why", [
    (FREQ.replace('"cd4_freq"', '"cd4_frequency"'), "cd4-freq, which does not write this title now"),
    (FREQ.replace("cd4-freq", "cd4-frequency").replace('"cd4_freq"', '"cd4_frequency"'),
     "cd4-freq, not in EXP01.qmd now"),
    (_chunk("cd4-freq", '# saveFig(p, title = "cd4_freq")\nsaveFig(p, title = "umap_by_group")'),
     "cd4-freq, which does not write this title now"),
    (_chunk("cd4-freq", 'saveFig(p, w = 5, h = 4, title = "cd4_freq", embed = TRUE)', "#| eval: false"),
     "cd4-freq, eval: false now"),
    (_chunk("cd4-freq", 'savefig(fig, title="cd4_frequency", embed=True)', language="python"),
     "cd4-freq, which does not write this title now"),
    (_chunk("cd4-freq", 'f2(p + labs(title = "CD4"), 5, 4, "cd4_frequency", embed = TRUE)'),       # by position
     "cd4-freq, which does not write this title now"),
    (_chunk("cd4-freq", 'f2(p, 5, 4, embed = TRUE)'), "cd4-freq, which does not write this title now"),   # the label
])
def test_a_retitled_relabelled_or_switched_off_chunk_is_reported(drift, chunk, why):
    _rc, out = drift({"EXP01.qmd": chunk + TABLE})
    assert f"[NO CHUNK (last saved by {why})]  cd4_freq" in out
    assert "1 with no chunk now" in out and out.count("[ok]") == 1


@pytest.mark.parametrize("notebooks", [
    {"EXP01.qmd": FREQ.replace("cd4-freq", "freq-new-label")},                       # relabelled
    {"EXP01.qmd": OTHER, "second.qmd": FREQ},                                        # moved
    {"EXP01-v2.qmd": FREQ},                                                          # notebook renamed
    {"EXP01.qmd": _chunk("cd4-freq", 'f2(p, title = paste0(GROUP, "_freq"))')},      # built at run time
    {"EXP01.qmd": _chunk("all-freq", 'for (m in M) f2(p, title = paste0("cd4", m))')},
    {"EXP01.qmd": _chunk("cd4-freq", 'f2(p, title = this_title)')},
    {"EXP01.qmd": _chunk("cd4-freq", "save_panel(p, group)")},                       # through a helper
    {"EXP01.qmd": _chunk("cd4_freq", "savefig(fig, embed=True)", language="python")},  # title = label
    {"EXP01.qmd": _chunk("cd4_freq", 'saveFig(p + labs(title = "CD4, treated"), w = 5, h = 4, embed = TRUE)')},
    {"EXP01.qmd": OTHER, "second.qmd": _chunk("cd4_freq", "f2(p, 5, 4, embed = TRUE)")},          # and moved
    {"EXP01.qmd": _chunk("cd4-freq", 'f2(one(m) + labs(title = "D1"), 5, 4, paste0(m, "_freq"), embed = TRUE)')},
])
def test_a_title_a_chunk_may_still_write_is_not_reported(drift, notebooks):
    first, body = next(iter(notebooks.items()))
    _rc, out = drift({**notebooks, first: body + TABLE})
    assert out.count("[ok]") == 2 and "NO CHUNK" not in out


@pytest.mark.parametrize("call, title", [
    ('f2(p, title = "a, (b)", w = 5)', "a, (b)"), ("f2(p, title = 'a')", "a"), ('f2(p, 5, 4, "a")', "a"),
    ('saveTable(x[, 1:2], "a", digits = 3)', "a"), ('f2(p + labs(title = "b"), 5, 4)', ""), ("f2(p, w = 5)", ""),
    ("f2(p, title = NULL)", ""), ('f2(p, title = paste0("a", k))', None), ("f2(p, W, H)", None),
    ('f2(p, 5, 4, sprintf("a_%s", k))', None), ("savefig(fig, **more)", None), ('savefig(fig, f"a_{k}")', None)])
def test_the_title_of_a_saver_call_is_its_own_argument(call, title):
    assert figsync._saver_title(call) == title


def test_a_notebook_that_is_gone_is_named(drift):
    _rc, out = drift({"second.qmd": OTHER + TABLE})
    assert "[NO CHUNK (last saved by cd4-freq of EXP01.qmd, not in the analysis folder now)]  cd4_freq" in out


def test_at_project_scope_a_moved_chunk_is_found_in_the_folder_of_the_entry(tmp_path):
    (tmp_path / "a.qmd").write_text(OTHER)
    (tmp_path / "b.qmd").write_text(FREQ)
    entry = {"title": "cd4_freq", "chunk_label": "cd4-freq", "qmd_path": str(tmp_path / "a.qmd")}
    assert figsync._chunk_check(None)(entry) is None
    (tmp_path / "b.qmd").write_text(OTHER)
    assert figsync._chunk_check(None)(entry) == "cd4-freq, not in a.qmd now"


# savefig(fig, "cd4_freq", chunk="cd4-freq") in a script or a Jupyter notebook names a chunk too
@pytest.mark.parametrize("entry", [{"chunk_label": None}, {"qmd_path": None}, {"qmd_path": "analysis/figs.py"},
                                   {"qmd_path": "analysis/EXP01.ipynb"}])
def test_an_entry_without_a_chunk_of_a_quarto_notebook_is_not_judged(drift, entry):
    _rc, out = drift({"EXP01.qmd": OTHER}, **entry)
    assert out.count("[ok]") == 2 and "NO CHUNK" not in out
