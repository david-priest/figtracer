---
experiment_id: {{exp_id}}
project: {{project}}
title: {{title}}
role: hub                   # this experiment's central note (figtracer resolves the hub by this)
status: planning            # planning → staining → acquired → analysing → done | blocked
platform: {{platform}}      # CyTOF | flow | 10x_5p | 10x_3p | other
samples: {{samples}}
panel: "{{panel_ref}}"      # → protocol / staining-list sheet
data_dir: "{{data_dir}}"
analysis_qmd: "{{analysis_qmd}}"
exports_dir: "{{exports_dir}}"
runs: 0                     # acquisitions under runs/ — `figtracer run sync` maintains this
notecheck_sections: [Analysis, Conclusions]   # notecheck checks numbers under these headings only; delete the line to check the whole note
git_commit:                 # filled from f2 MANIFEST once figures are made
created: {{date}}
updated: {{date}}
tags: [{{project}}, {{platform}}]
---

# {{exp_id}} — {{title}}

**Project context:** {{context}}

**Related:** {{related}}

**Asking:** _one-sentence scientific question._

**Design:** _platform / samples / conditions / panel in one line._

**Caveats up front:** _batch / staining / instrument / analysis caveats that affect interpretation._

- **Protocol / panel:** [[{{panel_ref}}]]
- **Data:** `{{data_dir}}`
- **Analysis:** `{{analysis_qmd}}`
- **Figures:** `{{exports_dir}}`

---

## 1. Panel / design

{{panel_block}}

{{sample_block}}

## 2. Wet-lab run

The wet-lab record (each day as run, bench counts, departures from the protocol) is in [[{{exp_id}} — run record]].

## 3. Analysis

_Link the qmd; key processing decisions. Figures land below via `figtools embed`._

## 4. Conclusions

_What did we learn? Next experiment?_

### Carry-forward to the next run

<!-- notecheck:off -->

_Flags the next run must act on: protocol changes, budget adjustments, controls that failed, things to test. **One bullet per flag, each stating the action, not just the observation.** If a flag has been made durable elsewhere (a `Protocols/derived/*.md` step, a `protocol.yaml` change), link it here — this section is the index, not the only copy._

_Read every prior run's carry-forward before authoring the next `protocol.yaml` (see the `figtracer-experiment` skill, lifecycle step 2)._

<!-- notecheck:on -->

## Runs

_One folder per acquisition under `runs/`. `figtracer run new --run <NAME>` creates one; `figtracer run sync` rewrites the table below. Edit prose around it freely — only what sits between the markers is regenerated._

<!-- figtracer:runs:begin -->
_No runs yet — `figtracer run new --run <NAME>`._
<!-- figtracer:runs:end -->

---

# Log

## {{day}}

### Experiment created

- Scaffolded {{date}} from the `{{template}}` template.
