# Research library

Background reading for this project: books, PDFs, webpages and other
people's code that informed a decision. This folder holds **our own
notes** about each source. The originals live outside git.

## Two places, on purpose

| What | Where | In git? |
|---|---|---|
| The original (PDF, saved page, cloned repo) | `references/` at the repo root: `books/`, `web/`, `repos/` | **No.** Gitignored. |
| Our note about it | `docs/research/<source>.md` | Yes |

**Why the originals stay out of git:**
- **The repo is public.** Most books, paid PDFs and many webpages are
  copyrighted; committing them would republish them.
- **Size.** A binary file stays in git's history forever, even after
  it's deleted.
- **What Claude can reuse.** A two-page note is cheap to read in every
  session; a 300-page book is not. The note is the part that gets used.

**Back up `references/` yourself** (e.g. to the NAS). Git won't, and
it has happened before: the color book's PDF was lost from this
machine, and its note below was rebuilt from what CLAUDE.md recorded.

**Never put real group data here** (names, addresses, the historical
spreadsheet). Same rule as the rest of the repo.

## Index

| Source | Kind | Note | Original | Used for |
|---|---|---|---|---|
| Sean Adams, *The Designer's Dictionary of Color* | Book (PDF, image-only) | [designers-dictionary-of-color.md](designers-dictionary-of-color.md) | Missing (was `extras/`) | The pre-Brasa dark theme (history) |
| Corrales del Sur, *Calculadora de Asado* | Webpage + its JavaScript | [corralesdelsur-calculadora-de-asado.md](corralesdelsur-calculadora-de-asado.md) | `references/web/2026-12-03-corralesdelsur-calculadora/` | Brasa's own `/calculadora` (first version) |

Add a row for every new note.

## How to add a source

1. Put the original in `references/books/`, `references/web/` or
   `references/repos/`. For a webpage, save a dated copy
   (`2026-12-03-page-name.md` or `.pdf`): pages change and vanish.
   For a repo, clone it into `references/repos/` and record the commit.
2. Tell Claude where it is and what you want from it.
3. Claude writes `docs/research/<source>.md` from the template below
   and adds a row to the index.
4. If the source leads to a real decision, that decision also gets an
   ADR in `docs/adr/`. The note says what the source says; the ADR says
   what we decided.

## Note template

```markdown
# <Title>

| | |
|---|---|
| Source | <author, title, edition / URL / repo> |
| Original | <path under references/, or "missing"> |
| Licence | <copyright / CC BY / MIT / ...; can we copy from it into this public repo?> |
| Read | <YYYY-MM-DD>, <by whom> |
| Used for | <what it informed; link the ADR or CLAUDE.md section> |

## Summary
<two or three sentences: what the source is and why it matters here>

## Findings
- <finding, in our own words> (p. 93 / section / URL anchor)

## Not applicable / rejected
- <what we read and chose not to follow, and why>
```

Write findings **in our own words, with page numbers or anchors**, so
they can be checked against the original. Short quotes are fine; long
copied passages are not (public repo).

For a repo, the licence line decides what we may do: MIT/BSD/ISC code
can be borrowed with its notice; share-alike (GPL, CC BY-SA) cannot go
into this repo at all; no licence means look, don't copy.
