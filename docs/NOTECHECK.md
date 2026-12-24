# notecheck: what is checked and how a note scopes it

The README's [Numbers and tables](../README.md#numbers-and-tables) says what notecheck reports. This page covers documents, section scoping, exemptions and the console log it reads.

A deck or Word document recorded against the experiment ([DOCUMENTS.md](DOCUMENTS.md)) is read with the notes: every number on every slide or in every paragraph, reported by slide or paragraph, with Word's tracked changes resolved as on accept.

A note declares which of its numbers are claims about the analysis. A wet-lab note is mostly bench record (volumes, spin speeds, event counts read off an instrument's own export), and none of that was meant to come from the analysis.

```yaml
notecheck_sections: [Analysis, Conclusions]   # check only the numbers under these headings
notecheck_ignore: [209]                       # single values that are not results
```

`notecheck_sections:` lists heading prefixes, and only numbers under those headings are checked; without the key the whole note is. A heading is compared without its number and case, so `Analysis` matches `## 3. Analysis`, and a listed heading covers its subsections down to the next heading at its own level or above. A listed prefix that no heading carries is reported as `missing-section`, so a renamed heading cannot turn the scope into a silent pass. The wet-lab template `figtracer new` scaffolds sets the key to `[Analysis, Conclusions]`. The key applies to markdown notes; a `.docx` is always checked whole.

Inside a checked section, a paragraph that quotes an external source (an instrument's statistics, a figure made in another tool) goes between `<!-- notecheck:off -->` and `<!-- notecheck:on -->`. The markers work on their own lines or inside a sentence, and an `off` that is never closed runs to the end of the note. Numbers between them that the outputs do not contain are counted as suppressed in the summary line and listed under `suppressed` in `--json`, as the ones matched by `notecheck_ignore:` are, so the opt-out stays visible. The wet-lab template wraps the body of its Carry-forward subsection this way: it sits under Conclusions, and what is written there is bench values for the next run.

A number written with an exponent is one number: `3.2e-16`, `3.2 × 10^-16` and `3.2×10⁻¹⁶` are the same value, in a note and in the outputs, and it is matched at the significant digits the note writes. An exponent without a sign is not read in a note, since `2E7` is as likely a name; `3e6` in a protocol or run ledger is read, so it is the source of `3 × 10⁶` in the note.

The console corpus reads `session.log`, an append-only log in the format figtracer specifies in [docs/SESSION_LOG.md](SESSION_LOG.md): one block per run, with a marker per chunk. `figrun` writes a block for every run it makes, R or Python. Interactive runs are recorded when the notebook calls a logger that writes the same format; that document lists the writers. What a notebook printed is history once the notebook is no longer in the analysis folder (renamed, archived, deleted), except a chunk that a notebook there also has and has not run yet: that is what a rename alone leaves, and the report names the old notebook. A run that names no notebook counts as that notebook's when no other one has the chunk. A run without chunk markers is history once every notebook in the folder has run.
