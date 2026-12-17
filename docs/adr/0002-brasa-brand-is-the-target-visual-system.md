# The Brasa brand is the target visual system; style.css migrates to it in its own issue

The committee approved a visual identity for the app, "Brasa" (manual v2.0, November 2026, "old money Texas"): a B-with-flame logo, a light palette with Burdeo Montura as the brand color (plus Pergamino, Nogal, Cuero Crudo, Verde Potrero and Gris Ceniza) and two fonts (Besley, Libre Franklin). v2.0 replaced a first orange version (v1.0) before anything was built on it. From now on, `docs/brand/BRAND.md` is the reference for any change to colors, type, logo or icons, and the master logo files live in `docs/brand/logo/`. The current 2.1.0 look (dark walnut, burgundy, EB Garamond + Inter) stays in `static/style.css` until a dedicated migration issue moves the whole app at once.

## Considered Options

- **Restyle the app in the same pull request as the guide.** Rejected: it would mix a documentation change with a visual change touching every page, and that is hard to review. The move from dark to light also needs its own check of contrast, the Plotly charts, the cow diagram and the calendar.
- **Restyle page by page as other work touches each page.** Rejected: for weeks the app would show two visual systems side by side.
- **Keep the brand only in the slide manual, outside the repo.** Rejected: Claude Code and contributors read the repo, not the deck. A guide that has to be remembered and pasted in each time gets skipped.

## Consequences

- `CLAUDE.md` points to `BRAND.md`, so every Claude Code session sees the rule without being told.
- Until the migration, the "Visual design" and "UI refresh (2.1.0)" notes in `CLAUDE.md` still describe what is live. `BRAND.md` describes where the app is going.
- `style.css` already routes every color and size through `:root` variables, so most of the migration is re-pointing them. `BRAND.md` proposes the mapping.
- The brand keeps the app's burgundy and its green "Añadir Asado", so the migration is mostly lighter surfaces, new fonts and the header in burgundy.
- Open for the migration: re-validating the per-user chart palette on a light surface, and whether to adopt the bottom menu that BRAND.md proposes (a navigation change).
- Pantone references are not defined yet. They get chosen with the printer for merchandise and don't affect the app.

## Applied in 3.0.0 (issue #23)

The migration shipped as planned, in one change. Decisions taken while applying it:

- **Brasa is the app's name**, not only its look: the tab title, the login logo and the footer say Brasa. "Asado" stays the word for the activity (see `GLOSSARY.md`). The URL and the repository keep the name `asados`; renaming those is a separate, bigger decision.
- **Light only, for now.** No dark mode; one theme to keep within the contrast table.
- **The header is the B plus the group's name**, as BRAND.md's header pattern says, not the B next to the BRASA logotype: two logo files side by side would be the horizontal version BRAND.md forbids.
- **The per-user colours were replaced** with a palette checked for the cream page (the old one was built for the dark surface). Everyone's colour changed.
- The bottom menu, the podium medals and the selectable icon circles stayed out, as their own issues (#24, #25, #26).

## Rules, not page designs (December 2026)

BRAND.md had started to read like a set of screen designs ("the leader
gets a Banda section", "a 60 px circle"), which tied every new page to
what was imagined in November. It was split in two: **rules** (spirit,
colour roles, contrast, type, logo), which stay binding, and
**examples** (section 3), which show how the rules have been applied
and are no longer required. One rule changed: **Nogal may be a dark
surface in the app for something the group earns** (the leader, a
record, a streak), one per screen, with Pergamino text and Cuero
highlights; before, it was only for print and merch. A "no gloss, glass,
gradients or drop shadows" rule was written down; it was already the
practice. Approved by the committee before merging.
