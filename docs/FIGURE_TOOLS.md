# Figure tools for renders

Commands for the files a saver writes, beside the figure loop in the [README](../README.md).

## PDF to PNG

`figtracer fig rasterise <figure.pdf> -o <figure.png> --dpi 300` — the PDF-to-PNG step `sync` uses, for a script that makes its own PNGs from PDF renders. Both run poppler's `pdftoppm` with the unembedded Helvetica of a base R `pdf()` file mapped to Arial, because on macOS poppler otherwise draws bold and oblique Helvetica as regular. Where Arial is not installed the PDF is rasterised as `pdftoppm` does by default, and one warning says so.

## Superscript marker signs in a VectorCraft document

`figtracer fig superscript <figure.vectorcraft> --apply` — set the + and - of marker names (PD1+, CD45RA-) as superscript inside each text object of a VectorCraft document, with VectorCraft's command-line tool; a hyphen sign becomes a minus (U+2212) first, unless `--keep-hyphens`. Without `--apply` it lists the signs it would set. A PDF or SVG is converted to a VectorCraft document first, and the output is kept only if its text objects have the same count and ids as the input's, and the same text apart from those hyphens, so no text box is split. It is also refused when a character is not in the font it is set in, so that VectorCraft would draw it in its fallback font (Source Sans 3) and a `.ai` exported from it would embed that font: when a font lacks more characters than in the input, or lacks any in a font the run set a U+2212 in. The refusal names the characters and the text objects that hold them; `--accept-missing-glyphs` writes the output anyway, with the same report.

## The Arial policy of the bundled R saver

R figures saved with the bundled `saveFig()`, or with another saver that calls the same exporter (`figtracer fig typography --r-helper` prints its path), follow a shared Arial policy. PDF saves embed real regular, bold, italic and bold-italic Arial faces and keep text editable. Literal name hyphens are repaired at the PDF encoding boundary; genuine numeric negatives retain their minus signs. SVG/PNG saves render with Arial. This needs Ghostscript, fontconfig and all four Arial faces; missing fonts stop the export instead of silently substituting another face. `figrun` also checks PDFs from older writers, normalizes SVG fonts, and refuses an older PNG writer whose font policy cannot be verified after rasterisation. `figtracer fig typography generated.pdf` applies the PDF check to an existing generated file.
