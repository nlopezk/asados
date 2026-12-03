# The Designer's Dictionary of Color

| | |
|---|---|
| Source | Sean Adams, *The Designer's Dictionary of Color* (Abrams) |
| Original | **Missing.** Was a PDF in `extras/` (never committed); no longer on this machine. Image-only pages, no text layer. |
| Licence | Copyrighted book. Notes and page references only. |
| Read | Before 1.0.0 (2026), pages rendered to PNG with PyMuPDF and read as images |
| Used for | The dark "old money Texas classic" theme, live until 2.2.1. **Superseded** by the Brasa brand in 3.0.0 (`docs/brand/BRAND.md`, ADR 0002). |

> Rebuilt on 2026-12-03 from the "Visual design (HISTORY)" section of
> CLAUDE.md, which is the only surviving record of what was read. The
> page numbers come from there and haven't been re-checked against the
> book.

## Summary

A colour-by-colour reference: each chapter covers one hue, its other
names, its cultural meanings and examples of it used well. It was used
to ground the pre-Brasa palette in something other than a mood board.
It's history now: Brasa replaced every colour and font it informed.

## Findings

- **Brown** (p. 209): a palette built from shades of brown can read as
  sophisticated and solid. Backed the walnut and leather backgrounds.
- **Scarlet** (p. 93): its other names include burgundy and brick; its
  cultural meanings are prestige and power (cardinals' robes, the
  House of Lords' benches), not fire. That's why the accent became a
  burgundy rather than the brighter orange-red it started as.
- **Metallic** (p. 245): gold adds elegance and richness, but overused
  it cheapens the result. Gold was kept to the navbar rail, the
  current-page underline and one rule above the footer.
- **The book's own typography**: headings and body are one classic,
  moderate-contrast serif in the Garamond/Caslon tradition. Led to EB
  Garamond for headings, replacing Fraunces.
- **The book's section labels** ("CULTURAL MEANINGS", "SUCCESSFUL
  APPLICATIONS") are small, uppercase and letter-spaced. Copied into
  table headers and small meta labels (form labels dropped it in 2.1.0).

## Not applicable / rejected

- Everything above was replaced by Brasa in 3.0.0. Keep this note for
  the reasoning, not as a guide to the current look.
