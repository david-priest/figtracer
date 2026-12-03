---
experiment_id: {{exp_id}}
project: {{project}}
title: {{title}}
role: hub                   # this experiment's central note (figtracer resolves the hub by this)
status: analysing
data_dir: "{{data_dir}}"
analysis_qmd: "{{analysis_qmd}}"
exports_dir: "{{exports_dir}}"
notecheck_sections: [Results]   # notecheck checks numbers under these headings only; delete the line to check the whole note
created: {{date}}
updated: {{date}}
tags: [{{project}}]
---

# {{exp_id}} — {{title}}

**Question:** _one sentence._

## Results

## Conclusions

---

# Log

## {{date}}

- Scaffolded {{date}} from the `{{template}}` template.
