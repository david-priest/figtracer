---
experiment_id: DEMO-cell-counts
project: DEMO
title: cell counts
role: hub                   # this experiment's central note (figtracer resolves the hub by this)
status: analysing
data_dir: "figtracer-demo/Analysis/DEMO-cell-counts/data"
analysis_qmd: "figtracer-demo/Analysis/DEMO-cell-counts/analysis/DEMO-cell-counts.qmd"
exports_dir: "figtracer-demo/Analysis/DEMO-cell-counts/outputs"
notecheck_sections: [Results]   # notecheck checks numbers under these headings only; delete the line to check the whole note
created: 2026-11-05
updated: 2026-11-05
tags: [DEMO]
---

# DEMO-cell-counts — cell counts

**Question:** _one sentence._

## Results

Treatment recovered 19 cells, the most of the three conditions. (This sentence was typed by hand; figtracer did not write it.)

<img src="attachments/DEMO-cell-counts_cell_counts_bar.png" width="720" alt="cell_counts_bar">
_Cells recovered per condition._

<!-- figtracer:table DEMO-cell-counts:cell_counts:begin -->

| condition | cells |
| --- | --- |
| Control | 12 |
| Treatment | 23 |
| Recovery | 15 |

<!-- figtracer:table DEMO-cell-counts:cell_counts:end -->

## Conclusions

---

# Log

## 2026-11-05

- Scaffolded 2026-11-05 from the `analysis_note` template.
