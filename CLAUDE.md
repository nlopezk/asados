# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Context for Claude Code (or any AI assistant) working on this project.
This captures the REASONING behind decisions — the "why," not just the
"what" — since that's usually lost when only reading code.

## What this project is

A Flask + SQLite web app for tracking "asado" (BBQ) events among a
group of friends: who attended, what/how it was cooked, and a points
system per participant. Built incrementally, phase by phase, by a
beginner Python coder learning as they go — **please keep comments
detailed and explanatory in any code you write or edit**, the same way
the existing code is commented. Prefer explaining WHY, not just WHAT.

## Brand: read docs/brand/BRAND.md before any visual change

Any change to colors, fonts, the logo, icons, the favicon or the look of
a page follows `docs/brand/BRAND.md` (the "Brasa" identity, approved by
the committee in Nov 2026; decision in
`docs/adr/0002-brasa-brand-is-the-target-visual-system.md`). Logo
masters are in `docs/brand/logo/`: use those SVGs and never redraw the
logo or type "BRASA" in a font. **Brasa is live since 3.0.0** (issue
#23) - see "Brasa (3.0.0)" under Architecture for how it was applied
and what was decided along the way. Things to keep straight:
- **Brasa is the app's NAME; an asado is the activity** (GLOSSARY.md).
  The tab title, the login logo and the footer say Brasa; "Añadir
  Asado", "Base de Asados" etc. stay. The URL and the repo are still
  `asados` - renaming those was deliberately left out.
- **The app serves byte-identical copies of the masters** from
  `static/brand/` (Flask doesn't serve `docs/`). Copy a file over when
  the committee updates it; never edit either. The smoke test compares
  them byte for byte.
- **New colors and sizes still go through `:root` variables.**
  BRAND.md's contrast table decides which text may sit on which
  background. Burdeo is the brand color and marks what's active; Cuero
  Crudo only ever sits on Burdeo or Nogal.
- **BRAND.md sets RULES, not page designs** (Dec 2026, ADR 0002):
  spirit, colour roles, contrast, type and logo are binding; section 3
  is examples of how they've been applied, not a layout to copy. Nogal
  may be an app surface only for something EARNED, one per screen.

## Commands

There's no build step, package manifest beyond `requirements.txt`, or
test runner configured — this is a single-process Flask app run
directly with Python.

```bash
# Install dependencies
pip install -r requirements.txt

# EVERY terminal job is a subcommand of manage.py (Dec 2026; it
# replaced nine separate scripts). `python manage.py --help` lists them.
# See "Project layout" below for where each one's code lives.

# Groups (v2.0+, see "Groups" below). `create-group` makes a NEW
# group's empty database + its first admin, and refuses to touch a file
# that already exists — it replaced the old init_db() one-liner, which
# would DROP every table of whatever database it was pointed at.
python manage.py create-group <slug> "<Name>" <admin_user> <admin_password> "<Admin name>"
python manage.py groups                    # groups, member counts, export tokens
python manage.py rename-group <slug> "<New name>"
python manage.py staff <username> on|off   # the backoffice flag (site-wide)
python manage.py create-staff <username> <password>

# Apply schema changes to EXISTING databases without wiping them: every
# migrations/mNNN_*.py, oldest first, on accounts.db and every
# registered group, stopping at the first failure. Each is additive and
# idempotent (an applied one says "already present") and prints
# before/after row counts. Run on EVERY deploy, AFTER `git pull` and
# BEFORE Reload (see "Rollout" in the Cortes section for why).
python manage.py migrate
python manage.py migrate --list                     # what's there, in order
python manage.py migrate --only 5 path/to/copy.db   # one migration, one isolated copy

# The one-time v2.0 conversion of a pre-v2.0 asados.db (copies, never
# modifies it). Archived: NOT part of `migrate`.
python -m migrations.archive.to_groups [--verify]

# Add a login to a group (no public sign-up page; group admins can also
# do it from /config). [role] is "admin" or "normal" (default "normal"),
# per group. Usernames are unique across the WHOLE site.
python manage.py create-user <group-slug> <username> <password> <name> [role]

# Fill ONE group with <count> randomly-generated asados/participations,
# for trying out filters/Base de Asados/CSV export without typing real
# data. The group is required on purpose — point it at a throwaway test
# group, never one whose standings matter.
python manage.py seed <group-slug> <count>

# On-demand backup of accounts.db + every group, into backups/accounts/
# and backups/<slug>/ (each group is also backed up automatically on
# every new asado — see "Automatic backups" below).
python manage.py backup [retention_days]

# Photos on Cloudinary no asado points at (see "Fotos (#28)").
python manage.py cleanup-fotos [--delete]

# Run the dev server (debug=True: auto-reloads, verbose error pages)
python app.py
# -> http://127.0.0.1:5000
```

There is no pytest suite. Changes used to be verified with ad-hoc
scripts using Flask's `test_client()` (login flow, form submission, API
responses, DB state after submission); those are now ONE reusable
script, run via the `smoke-test` skill:

```bash
python .claude/skills/smoke-test/smoke_test.py          # ~80 functional checks, throwaway data
python .claude/skills/smoke-test/smoke_test.py --all    # + every page vs a COPY of real data + Playwright layout sweep
```

Run it before considering any change "done", and extend it as part of
the change (see `.claude/skills/smoke-test/SKILL.md`), especially for
anything touching `calculate_points()`, `/api/points`, or the auth
routes. It never touches the real databases and proves it, with a
before/after hash of every real file.

**Project skills live in `.claude/skills/`** (committed, so they travel
with the repo): `smoke-test` (above), `new-migration` (every schema
change: template, checklist, and `compare_schema.py` to detect drift
between a database and `db/schema.sql`), and `release` (`/release` only:
version bump in all four places, CHANGELOG, tag, and the PythonAnywhere
checklist). The procedures live there; the rules stay in this file.

**`WORKFLOW.md` is the HUMAN-facing guide** — the user's own "what do I
do when..." checklist, organised by task, with copy-paste commands
labelled by where to type them (Claude / PowerShell / PythonAnywhere).
The user has said they often forget procedures, so it is load-bearing:
when a procedure changes (a new migration, command, skill, or deploy
step), update WORKFLOW.md in the same change. It deliberately repeats
the deploy migration list (section 7.2) and a cheat sheet (section 11),
so those are the two places most likely to drift.

## Research library: books, PDFs, webpages, other repos

Background reading the user feeds in lives in two places
(`docs/research/README.md` has the full procedure and a note template):
- **Originals go in `references/`** (`books/`, `web/`, `repos/`),
  which is gitignored. The repo is public and most of this material is
  copyrighted, so an original never gets committed - not even "just
  for now". Save webpages as a dated copy; record a cloned repo's
  commit.
- **Our notes go in `docs/research/<source>.md`**, committed: source,
  where the original is, licence, date read, what it informed, then
  findings in our own words with page numbers or anchors. Add a row to
  the README's index for every new note.
- **Read the note first; open the original only when the note doesn't
  answer the question.** When you do read an original, update its note
  with what you found, so the next session doesn't have to read it
  again.
- **A source's licence decides what may be copied into this repo.**
  MIT/BSD/ISC code can be borrowed with its notice; share-alike (GPL,
  CC BY-SA) cannot (same reason as the cow chart in "Cortes de
  vacuno"); no licence means look, don't copy.
- A decision a source leads to still goes in an ADR (`docs/adr/`).

## Collaboration: branches, pull requests, one releaser

Since Nov 2026 a second person contributes (`augustohechem`, write
access) alongside the owner (`nlopezk`, admin). The human guides:
`CONTRIBUTING.md` (the contributor's side) and `WORKFLOW.md` section 12
(the owner's side). The rules any Claude session here must follow:

- **Never commit to `main`.** Every task is a branch
  (`<who>/<issue>-<short-description>`) and a pull request into `main`.
  `main` is protected by a GitHub ruleset ("Protect main"): PR with one
  approval, no force-push, no deletion. The owner (admin role) is the
  only bypass - that's what lets `/release` push its version commit and
  tag directly. Don't use or suggest the bypass for ordinary work.
- **Only the owner releases and deploys.** If the person you're working
  with isn't nlopezk, don't run `/release`, don't bump `VERSION` /
  `CHANGELOG.md` / "Currently at", and don't give PythonAnywhere steps
  as theirs to run. Those lines change only in a release, on `main`,
  which is also what keeps them from conflicting between branches.
- **Real data never enters the repo, an issue or a PR** - unchanged, but
  now there are two people who could slip. A contributor works with a
  test group (`manage.py create-group prueba ...` + `manage.py seed`).
- **Squash and merge** is the merge style (one commit per PR on `main`);
  merged branches are deleted automatically on GitHub. After a squash
  merge, a local copy of the branch needs `git branch -D` (it looks
  unmerged to Git).
- **Before starting work, and before a release:** `git switch main` +
  `git pull`. Merges happen on GitHub, so local `main` is easily behind;
  `release_check.py` now refuses a `main` that's behind `origin/main`.
- **Schema changes in parallel:** two migrations on two branches need
  their order agreed; the one merged later goes last in README's deploy
  list (and WORKFLOW.md 7.2). Each must pass on its own.
- `.gitattributes` (`* text=auto`) keeps every text file stored with LF
  in the repo whatever each person's Git settings are - without it, a
  contributor's checkout could turn a one-word edit into an every-line
  diff. Every file was already LF; don't commit CRLF.

## Agent skills

### Issue tracker

GitHub Issues on nlopezk/asados (public: never put real group data in an issue), via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root, created lazily. See `docs/agents/domain.md`.

## Roadmap / phase status

(Source of truth: the `Phases` file at the repo root.)

Phase 1 – Core data model. Define what an "asado" entry looks like (date, host, meat types, quantity, guests, your point system variables, etc.) and get it stored/retrieved from SQLite via a Flask app with plain HTML pages (add entry, list entries).
Phase 2 – Simple login. Add basic username/password authentication so each person can log in before adding/editing entries. Start with Flask's session-based auth (no need for OAuth/Google login yet).
Phase 3 – Edit/delete + permissions. Let users modify only their own entries (or all entries, your call), with basic validation.
Phase 4 – Summary & stats. Aggregate queries (averages, totals, "best asador" leaderboard from your point system) — great intro to SQL aggregation and maybe a charting library like Chart.js.
Phase 5 – Make it responsive. Improve CSS/layout so it works well on phones, since that's your eventual mobile goal.
Phase 6 – Deploy. Put it online (e.g. Render, Railway, Fly.io — all have free tiers) so others can actually use it from their phones.
Phase 7+ – Advanced. Photo uploads, notifications, a proper mobile app wrapper (e.g. Capacitor) or React Native, richer stats/dashboards, etc.

**Currently at v3.4.0: Phases 1-6 are done, and Phase 4 is complete.**
3.4.0 added Augusto's Brasa Wrapped (#39), the Resumen ranking with
leader, medals and season replay plus headline tiles (#25, #1), and the
Perfil page (#34), whose levels and badges are edited in the backoffice
(new Perfil section) and explained by "?" sheets on the profile.
3.3.0 added the staff Backoffice, part 1: the scoring weights moved
from config.py into accounts.db and are edited at /backoffice (ADR
0004; Cortes and Calculadora settings are parts 2 and 3, not built yet).
3.2.0 added the Calculadora de Asado (#7) under a new Herramientas
page, and reshuffled the navbar (see "Calculadora de Asado" and the
navbar notes below).
3.1.0 added photos: a Galería per asado, stored on Cloudinary (#28) -
the first Phase 7+ item (see "Fotos (#28)" below).
3.0.0 renamed the app Brasa and moved it to the committee's Brasa brand
(light theme, new fonts and logo; see "Brasa (3.0.0)" below, #23).
2.2.0 added the home page's calendar (#5) and planned asados, which only
count once a member confirms them (#17); 2.2.1 refined the calendar.
2.0.0 also turned the app multi-group (one site, several separate
competitions, one database file per group) — see "Groups" below. That
isn't one of the original phases; it was requested once the app was
in real use and other friend groups wanted their own.
Phase 4's leaderboard shipped as the "Resumen" page and its charting
shipped in 1.2.0 — **Plotly, not the Chart.js the roadmap floated**
(see "Resumen's chart" for why), used on `/usuario/<id>` (and on
`/resumen` until the ranking's replay replaced its line chart, #25). The last missing piece of Phase 4, a row of headline
KPI tiles, was built for GitHub issue #1 (see "Resumen's headline
tiles" below; the wishlist moved from CHANGELOG.md to GitHub Issues in
Oct 2026).
Phases 5 and 6 were deliberately done out of order, ahead of Phase 4,
at the user's request. Phase 7+ has started with photo uploads (3.1.0, #28). Phase 3 deliberately deviated from its
own description above: editing is open to **every** logged-in user (not
"only your own entries"), while deleting is **admin-only** — see the
"Edit/delete permissions" note below.

**v1.0.0 also marks the first release holding the group's REAL data** —
imported from the historical spreadsheet, replacing the randomly-seeded
test data. **The local copy holds 239 asados / 269 participations, and the LIVE
database holds more still** — the group has been adding asados through
the live site since the data was last pulled down, so any count
written down here is a snapshot, not a fact to rely on. (The
historical import itself was 234/264, from v1.0.1's corrected
`Base Histórica v2.csv`; v1.0.0 shipped with the v1 file's 232/262 —
see the CHANGELOG for what changed.) **Count it, don't quote it.** Two
consequences worth knowing before touching anything data-related:
- **The local data files are real, irreplaceable data.** Before this,
  wiping the database cost nothing. It now costs the group's whole
  history, and `backups/` is the only copy (same disk — see
  "Automatic backups"). Since v2.0 that data lives in
  `groups/parrilla-y-alma.db` (+ the logins in `accounts.db`); the old
  `asados.db` is kept untouched as the 1.x fallback. `init_db()` no
  longer exists, precisely because it was a one-liner that wiped this.
- **Imported points were frozen exactly as the spreadsheet had already
  calculated them**, not recalculated through `config.py`. That's the
  same freezing rule the app already follows everywhere else, and it's
  why the historical numbers are internally consistent even though
  `config.py`'s weights have since been edited (`Bifes Vacuno` 0.7→1,
  `Chuleta de Cerdo` 0.3→0.7, `Kanka` 0.8→1, `Horno de barro` 0.3→0).
  (A local `config beta.py` held the OLD weights as a backup; it was
  deleted in Dec 2026. Since then the weights live in the backoffice,
  with their history in `ajustes_registro`.)

**The spreadsheet is the source of truth for history, and it gets
CORRECTED — expect re-imports, not just one import.** `Base Histórica
v2.csv` fixed a real error in the original: Gas cocción had been scored
at weight 0.5 in the spreadsheet while `config.py` has always said 0.7,
so 98 rows (every Gas asado) carried slightly low points. The v2
re-import brought the stored points AND the frozen `coccion_weight`
column into line at 0.7, and added two new asados (14 and 15 Aug 2026).
Points still come from the SPREADSHEET's own numbers rather than being
recalculated by `config.py` — the freezing rule is unchanged; what
changed is that the spreadsheet itself was wrong and got fixed at
source. If a v3 ever lands, re-import the same way (verify row counts
and the total reconcile, then check `coccion_weight`/`superficie_weight`
are consistent per category — a points-only update would leave Base de
Asados showing a weight that can't produce the points next to it).

**Watch the rounding when reconciling a re-import.** The spreadsheet
carries 3- and 4-decimal points values (`0.616`, `0.4312`); the app
stores 2 decimals, same as `calculate_points()`'s own `round(x, 2)`.
Summed over 264 rows that's a ~0.04 gap between the CSV total and the
database total, and it is EXPECTED, not a failed import. Reconcile by
comparing the multiset of ROUNDED per-row values (which matches
exactly), not the raw grand totals.

**Phase 5 (mobile responsiveness) turned out to need very little new
work** — the app was already close to fully responsive as a side
effect of earlier passes (flexbox layouts with `flex-wrap`,
percentage-based widths, the dedicated `.spreadsheet-wrapper` scroll
container for Base de Asados). Verified at 375px and a stress-test
320px viewport with Playwright screenshots + a horizontal-overflow
check script; found and fixed two real issues rather than a broad
rewrite:
- `.nav-link` tap targets measured ~36px tall — under the ~44px
  minimum recommended for touch. Bumped padding, but ONLY inside the
  existing `@media (max-width: 480px)` block — the desktop navbar
  didn't need the extra height.
- The Leaflet map picker in the location modal (`.map-modal-content`/
  `.map-picker`) was cramped on a phone screen (previously ~300px of
  usable map width) — now widens the modal and uses `60vh` for the map
  height on small screens, giving real room to tap a precise spot.

If you add a new page or component, check it at both breakpoints
before considering it done — this app's whole layout language (flex +
`flex-wrap` + percentage widths, no fixed pixel widths on containers)
is what made the rest of the app responsive almost for free; keep
using that pattern rather than fixed widths.

**The navbar has two presentations from ONE set of links: a
horizontal row above 1202px, a "☰" dropdown at/below it.** Previously
there was only the row, and below ~1025px it wrapped into a two- and
three-row clump of pills — measured at **216px tall on a 375px phone
(≈31% of the visible screen, ≈38% at 320px) before any content
appeared at all**; it's 57.5px since Brasa (3.0.0's fonts; 67px
before). The links exist exactly once in
`base.html` (a phone-only duplicate menu would be a second place to
forget when adding a section); `.nav-toggle` + the
`@media (max-width: 1202px)` block in style.css do all the switching,
and `toggleNav()` in `base.html` only ever toggles a single `.open`
class.

**On-screen order (both presentations share it): Añadir Asado, Inicio,
Resumen, Base (Base de Asados), Herramientas, Config, Actividad, then
the ACCOUNT group (username + Salir) behind a thin divider.** The
username is a LINK to your own profile (`/usuario/<g.user_id>`), marked
current only on your own profile; Herramientas (`/herramientas`) holds
the tools, today the Calculadora, and stays marked while you're in one.
Ubicaciones has no navbar link since Dec 2026: it's a card on Config,
and its routes are in `config_endpoints` so Config stays marked there. (2.1.0 moved
Actividad in front of the name: it's a section, while the name and
Salir are about the person, so they're grouped apart. The links are
quiet text with Lucide line icons since 2.1.0, no filled pills - see
"UI refresh (2.1.0)" below.) Añadir Asado leads because it's the one ACTION among
otherwise purely navigational links (see `.nav-link-add` below);
Inicio comes right after it — the 🔥 Asados logo has always linked
home too, but a logo isn't always registered as clickable NAVIGATION
at a glance, so an ordinary nav item makes "back to the list" as
discoverable as every other section, rather than depending on someone
noticing the flame icon specifically. Actividad sits after the
username deliberately, since it's a "look something up" page rather
than a place you're likely headed straight from login, and putting the
two logout-adjacent items (Actividad, Salir) at the tail keeps the
front of the row for the pages used most.

Three things here are load-bearing and easy to undo by accident:
- **The breakpoint is measured, not conventional, and it MOVES when
  the links do.** It started at 1026px (six links), got re-measured to
  1125px the moment a seventh link ("🏆 Resumen") was added, and again
  to 1168px when an eighth ("Inicio") was added — each time walking a
  real browser width by width to find the EXACT boundary. **v2.0.1
  found that "exact" had a hidden variable: the display name.** The
  username sits in the same row, so 1168px was only right for the
  4-letter name it was measured with ("Admin A" needed 1182px, a
  16-letter name 1242px), and for everyone else the links wrapped
  between those widths. The smoke-test skill's browser sweep caught it.
  Fixed in two parts: `.nav-username` is capped at `14ch` with an
  ellipsis (full name in a `title` tooltip; the phone dropdown lifts the
  cap), which makes the worst case a fixed number (measured: one 67px
  row down to 1228px with any name), and the breakpoint is that worst
  case plus ~20px for font-rendering differences between browsers/OSes
  — 1250px. **2.1.0's quiet navbar re-measured to 1218px with the
  longest name, so it became 1240px** (the icons ate roughly what
  dropping the pill padding saved). **Brasa (3.0.0) moved it to
  1260px**: new fonts, and the GROUP's name now sits in the header
  next to the B, capped at `15ch` (`.nav-group-name`) for the same
  reason the username is capped. Measured: one clean row down to
  1240px with the longest display name AND longest group name. An
  18ch/18px name pushed it past 1300px, which would have cost 1280px
  laptops the one-row navbar - hence the tighter cap. **Dec 2026 moved
  it DOWN to 1202px**: Herramientas was added and the display name
  became a link to your own profile (alone that measured 1392px, which
  would have cost 1280/1366px laptops the one-row bar), so to make room
  the label "Base de Asados" became "Base" (the page keeps its full
  title) and Ubicaciones left the navbar for a card on Config.
  Measured: one clean row down to 1182px with the longest names, +20px.
  Removing a link is the cheapest way to win width back. **Watch for a
  label wrapping INSIDE its link**: at 18ch the navbar still measured
  "one row" (77px, under the old 80px check) while "Añadir Asado" had
  broken onto two lines; the sweep now also requires every link to be
  the same height. Left at an old number, every width between the new
  and old breakpoints would have silently gone back to the squeezed,
  wrapping navbar this was built to eliminate. **If you add, remove, or
  rename a nav link, re-measure and update the number** — measure with
  the media query neutralised and a name LONGER than the cap, then add
  the margin; don't eyeball it. This has now needed correcting four
  times. `smoke_test.py --browser` reads the number from style.css and
  checks both sides of it with a worst-case display name and group name. It is
  also deliberately unrelated to the app's other 480px breakpoint,
  which answers "is this a phone?" (right question for stacking form
  rows), not "do these links still fit?".
- **`.navbar-right`/`.nav-username` were moved UP next to the other
  navbar rules, and must stay above that media query.** They used to
  sit ~400 lines lower. Since `.navbar-right { display: none }` inside
  the media query has the *same specificity* as the base rule's
  `display: flex`, source order alone decided it — and the base rule,
  being later, won. The result was a menu that stayed stubbornly
  visible on phones no matter what the media query said. Being inside
  a `@media` block grants no extra priority whatsoever.
- **`toggleNav()` toggles a CLASS, never `element.style.display`.** An
  inline style would persist after the viewport widened back past the
  breakpoint and would outrank the stylesheet's desktop rule, leaving
  the menu stuck hidden (or stuck as a dropdown) on a PC. A class can
  simply be ignored by the desktop CSS instead.

The dropdown is deliberately in normal flow (not `position:
absolute`/`fixed`), so it pushes content down while open rather than
floating over it — easier to follow on a phone, and impossible to
accidentally scroll content behind. Known cosmetic edge case, left
alone on purpose: resizing a *desktop* window from narrow-and-open to
wide leaves `aria-expanded="true"` on the now-hidden button until the
next page load. The visual layout is correct throughout, and a resize
listener wasn't worth adding for it.

**The navbar highlights whatever section you're currently in**, via a
`.nav-current` class assigned in `base.html` by comparing
`request.endpoint` (Flask's name for the view function handling the
current request — injected into every template automatically, same as
`g`) against small per-link lists (`home_endpoints`,
`config_endpoints` (which also covers Ubicaciones since Dec 2026), `base_asados_endpoints`).
Several sections needed a LIST rather than one endpoint: Base de
Asados also covers its own CSV export route, Ubicaciones/Config also
cover their create/edit/delete POST routes, and "home" covers both the
listing page and clicking into one asado's read-only detail page. This
is deliberately an endpoint check, not a URL-path check — matching on
`request.path` would have broken the moment a route took a variable,
e.g. `/asado/<id>`. "Salir" never gets `.nav-current`: it's an action
that ends the session, not a section you're "in", so highlighting it
would be misleading regardless of the current route.

The highlight itself is a `box-shadow: inset 0 -Npx 0 0
var(--color-highlight-on-accent)` underline (Cuero Crudo since 3.0.0,
and the current link's text turns Cuero too - BRAND.md's "current
section in Cuero"; it was brass/gold before), not a background-color change — `:hover` already uses
background-color for its own feedback, so reusing it for "current" too
would have made a hovered-but-not-current link look identical to a
resting current one. `box-shadow` over `border-bottom` specifically
because it respects the pill's own `border-radius` for free and adds
no layout height (a real border would either poke a square corner past
the rounded pill or need extra properties to avoid it, and would nudge
the current link a few pixels out of vertical alignment with its
neighbours). `.nav-link-add` needs its own follow-up rule for this
(scoped off the general one via `:not(.nav-link-add)`) so the
underline layers onto its green fill instead of the whitened
background every other current link gets.

**Gotcha hit twice while writing the `request.endpoint` comment block
above the nav in `base.html`: never spell out Jinja's own tag
delimiters as literal characters inside an HTML comment.** Jinja parses
its delimiters regardless of HTML comments — it has no concept of them
at all, they're purely an HTML-level idea — so writing out the literal
delimiter characters as descriptive prose ("write a set tag like
[the actual delimiter characters] set [...] [the actual delimiter
characters]") gets parsed as a real tag and breaks the template with a
`TemplateSyntaxError` on the next request. If this ever needs
describing again in a comment, spell it out in words ("curly-percent")
rather than typing the actual characters.

**`.nav-link-add` ("Añadir Asado") is the one navbar link with its own
fill** (`--color-green`/`--color-green-hover`, defined at `:root` next
to the other palette variables) instead of the shared translucent
white every other `.nav-link` uses — a deliberate, muted "old money"
hunter green (billiard felt, not a bright success-green) since it's
the one ACTION sitting among otherwise purely navigational links, and
it needed to read as different WITHOUT introducing a third accent hue
that fights the burgundy/gold palette. Same "dark fill, white text on
top" rule as `--color-accent` everywhere else in this app.

**Every link-styled component that sets its own `color` must repeat
that rule under `:visited` too — a real bug this app shipped, not a
style preference.** The browser's own `a:visited` rule has specificity
`(0,1,1)` (one element + one pseudo-class), which BEATS a plain single
class like `.nav-link` or `.secondary-button` at `(0,1,0)`. The
project's own `a:visited { color: var(--color-accent-text) }` (see
above) was therefore silently overriding `.nav-link`'s white the
moment a link had been clicked once — every navbar link turned a
brick-orange that was nearly illegible against the burgundy navbar
fill, and `.secondary-button`/`.primary-button` links (Exportar CSV,
Cancelar, pagination arrows) had the same latent bug. **Can't fix this
by deleting the global rule** — without it, browsers fall back to
their own default purple `a:visited`, which sits at the same
specificity and can't be beaten by a plain `a { }` selector either. The
actual fix is each component repeating `:visited` explicitly
(`.nav-link, .nav-link:visited { color: white; }` is `(0,2,0)`, which
wins) — that's why `.nav-link`, `.nav-link-add`, `.nav-title`,
`.secondary-button`, and `.primary-button` all now do this. **If you
add a new link-styled component and its color mysteriously changes
after being clicked once, this is why — add `:visited` to it, don't
touch the global rule.** `:visited` colors can never be read back via
`getComputedStyle()` (browsers deliberately lie about them, to block
history-sniffing attacks), so the only real way to verify a fix like
this is a rendered screenshot taken after actually visiting the link,
not a DOM/style assertion.

**Desktop content width: two tiers, via `--content-max-width`/
`--content-max-width-wide` (style.css) and an opt-in `.container-wide`
class.** `.container`'s original flat 700px cap (in `base.html`,
wrapping every page's `{% block content %}`) looked fine on a phone
but left a LOT of empty space on the sides of a normal desktop
monitor — especially noticeable on Base de Asados' 21-column table and
Ubicaciones' spreadsheet, which could genuinely use more room. Fixed
by giving `.container` a wider default (900px) and letting specific
pages opt into an even wider cap (1500px) via a new
`{% block container_extra_class %}` in `base.html` — only
`base_asados.html` sets this block to `container-wide` since 2.1.0
(Ubicaciones dropped it: its in-table fields now fill their cells, so
the page fits one 900px column with its form; Resumen uses its own
`container-resumen`, one 1180px width for every block on the page); every other page keeps the moderate 900px default
(a super-wide `.asado-form` would just stretch its `width: 100%`
inputs into awkwardly long single-line fields, so forms deliberately
stay at the narrower tier). **Neither tier affects mobile** — below
whichever cap applies, `.container`'s own `width: 100%` already fills
the screen; a bigger cap only matters once the viewport is wider than
it, which a phone never is. `/ubicaciones`' "Nueva Ubicación" form
needed one more fix on top: since it lives on a now-`container-wide`
page but is a normal vertical form (not a table), its own
`width: 100%` inputs would otherwise stretch across the full 1500px
container — capped independently via a `.form-narrow` class (480px)
on that one `<form>`.

**Base de Asados/Ubicaciones' tables now scroll with the PAGE, not
inside their own small boxed window.** `.spreadsheet-wrapper` used to
cap itself at `max-height: 70vh` with its own `overflow-y: auto` — a
genuinely separate, small scrolling region nested inside the page,
which felt cramped combined with the narrow container above. Removed
that height cap; the wrapper now just grows to fit its content, so the
page's own scroll takes over. `overflow-x: auto` stays (removing it
isn't an option — the table is legitimately wider than any reasonable
viewport), and it's STILL contained to just the table/wrapper, not the
whole page (verified via Playwright: `document.body.scrollWidth` stays
exactly at the viewport width at 1600px, 375px, and a 320px stress
test — no page-level horizontal scrollbar, only the table itself
scrolls sideways).

**Trade-off, and why it's unavoidable with plain CSS**: the column
header (`thead th`) no longer stays pinned to the top of the screen
while scrolling through a long table — a `position: sticky` on it was
removed rather than left in as dead code. `position: sticky` only
sticks relative to the nearest ancestor whose overflow isn't
`visible`. `.spreadsheet-wrapper` NEEDS `overflow-x: auto` for
horizontal scroll, and per how CSS overflow is specified, that alone
makes the wrapper (not the page/viewport) the sticky containing block
for anything inside it — regardless of whether the wrapper is actually
capped in height. So "the header sticks to the wrapper's own scroll"
and "the header sticks to the page's scroll" are mutually exclusive
once horizontal scroll is required on the same element; the earlier
version only had a sticky-feeling header because the wrapper WAS the
scrolling box back then. Getting a sticky header back on a page-
scrolling table would need a JS-driven fake header (a `position: fixed`
clone whose horizontal scroll offset is kept in sync via a scroll
listener) — real, nontrivial complexity that wasn't worth adding for
this.

**Phase 6 (deploy): live on PythonAnywhere's free tier**, not
Render/Railway/Fly.io. The deciding factor was SQLite: this app stores
its whole database as a single `asados.db` file, and Render's and
Railway's free tiers wipe their filesystem on every redeploy — that
would silently delete the database the first time you pushed a code
update. PythonAnywhere's free tier has genuine persistent storage
(SQLite just works, no volume/mount config needed) and stays always-on
(no Render-style cold-start sleep). A Synology NAS (self-hosted via
Docker + a volume mount + Cloudflare Tunnel) was seriously considered
and would also work well, but was set aside in favor of
PythonAnywhere's lower setup effort; revisit if full data ownership or
avoiding a third-party platform ever becomes a priority.

**Canonical live URL: `https://asados.pythonanywhere.com`** — hosted
under a dedicated PythonAnywhere account with username `asados`
(created specifically for this project), not tied to any one person's
own account. An earlier attempt was deployed under a personal account
(`nicolasalk.pythonanywhere.com`) first, then re-deployed from scratch
under the `asados` account for a cleaner, project-branded URL — that
personal-account deployment is retired; don't reference
`nicolasalk.pythonanywhere.com` anywhere going forward, and feel free
to delete that account/deployment whenever convenient (not urgent,
just no longer used).

**How the live deployment is actually wired up** (so a future update
doesn't require rediscovering this):
- Code lives at `/home/asados/asados` on PythonAnywhere (home dir
  `asados` containing a git-cloned folder also named `asados` — a bit
  confusing to read, but harmless), cloned from the same GitHub repo
  (`nlopezk/asados`) this local copy pushes to — deploying an update
  is `git pull` in a PythonAnywhere Bash console, then clicking
  **Reload** on the Web tab. There is no CI/CD; this manual two-step
  is the whole "deploy" workflow for now.
- Dependencies live in a virtualenv at
  `/home/asados/.virtualenvs/asados-venv` (created with
  `mkvirtualenv --python=/usr/bin/python3.10 asados-venv`), referenced
  from the Web tab's "Virtualenv" field.
- The Web app is configured as **Manual configuration**, not
  PythonAnywhere's Flask quick-start wizard (which would have
  generated its own app skeleton and fought with this one).
- The WSGI file PythonAnywhere generates (edited via the Web tab, not
  a file in this repo) does two things beyond the usual
  `sys.path.insert()`: it calls **`os.chdir('/home/asados/asados')`
  before importing `app`**. This matters because `app.py` finds
  `accounts.db`/`groups/`/`secret_key.txt` via bare relative paths
  (`"accounts.db"`, not an absolute path) — without the `chdir`,
  PythonAnywhere's WSGI process could run from some other working
  directory (e.g. the home directory) and the live site would look for
  its databases in the wrong place. Before v2.0 it would silently
  CREATE an empty one there; since v2.0 `connect_existing()` refuses
  to create a missing file, so the same mistake is an error page
  instead of a quietly empty site. The WSGI file needed no change for
  v2.0.
- `app.run(debug=True, ...)` at the bottom of `app.py` was **not**
  changed for deployment, and doesn't need to be: PythonAnywhere's
  WSGI server imports the `app` object directly and never calls
  `app.run()` at all, so that line only ever affects local
  `python app.py` runs.
- `secret_key.txt` and the databases are separate files on the
  PythonAnywhere filesystem from the ones on any local dev machine —
  expected and correct; never try to sync/share a secret key between
  environments.
- The live site was originally started with a fresh, empty database
  (the since-removed `init_db()` + one throwaway `testadmin` account)
  to use the deploy for testing first. **That is history: the real
  data is live, and the LIVE files are now the authoritative copy** —
  the group adds asados through the site, so it runs ahead of any
  local copy. Pulling it back down is a manual download via
  PythonAnywhere's Files tab — since v2.0, `accounts.db` AND the
  group's `groups/<slug>.db` together (a group file without its
  matching registry has nobody who can log in); README has the
  procedure. Save under dated names rather than straight over local
  files, and compare before replacing anything (the two diverge in both
  directions once local testing has happened). **Never upload a local
  database over a live one** without checking which is ahead.
- **The 1.x → 2.0 upgrade is a one-time procedure with its own
  checklist in README** (download → backup → pull → old migrations →
  `migrations/archive/to_groups.py` → Reload IMMEDIATELY → `--verify`). The gap
  between migrating and Reloading is the one moment data can be lost:
  the old code is still writing to `asados.db`, which has already been
  copied. `--verify` exists to catch exactly that.
- The automatic per-asado backup (`backup_database()`, called from
  `new_asado()` — see "Automatic backups" above) works identically in
  production: backups land in `/home/asados/asados/backups/<slug>/`
  on PythonAnywhere's own persistent disk, no extra deployment config
  needed for it.

## Architecture

Everything routes through `app.py` — there's no blueprint/package split
yet, just one Flask app with a handful of routes:

- `/login`, `/logout` — session-based auth (see below)
- `/` (`index`) — lists all asados, newest first, with each one's
  participants and points joined in. Accepts optional `?date_from=`/
  `?date_to=` (inclusive date range), `?year=`/`?month=` (match on just
  that PART of the date via SQLite's `strftime`, independent of each
  other — `month` alone means "that calendar month across every year"),
  and `?user_id=` to filter the list (a plain GET form in `index.html`
  auto-submits on change — no JS fetch needed for the dropdowns; the
  date range uses Flatpickr, see below), and `?page=` to paginate
  (`INDEX_PAGE_SIZE` = 30/page, filters and page compose together —
  page count is computed AFTER filtering). Also `?mes=YYYY-MM`, the
  month the calendar shows (independent of the filters; see "The home
  page's calendar")
- `/asado/new` (`new_asado`) — GET shows the form, POST inserts an
  `asados` row plus one `participations` row per selected participant.
  GET accepts `?date=YYYY-MM-DD` to start the form on that day (the
  calendar's "+")
- `/asado/<id>` (`view_asado`) — read-only detail page by default, with
  a hidden copy of the edit form revealed in place by an "Editar"
  button (pure client-side toggle, no reload/route) — see "Edit/delete
  permissions" below
- `/asado/<id>/edit` (`edit_asado`, POST) — saves changes; any
  logged-in user
- `/asado/<id>/delete` (`delete_asado`, POST) — deletes the asado and
  all its participations; admin-only
- `/api/points` — JSON endpoint used only by the live points preview
  in `new_asado.html`'s JavaScript
- `/base-asados` (`base_asados`) — "Base de Asados": a flat,
  spreadsheet-style view built from `BASE_ASADOS_QUERY` in `app.py`, a
  `participations LEFT JOIN asados LEFT JOIN users`. **One row per
  participation, not per asado** — an asado with 5 participants
  produces 5 rows here, repeating that asado's shared columns each
  time. This is the shape you want for a spreadsheet/CSV export (one
  line per person-at-an-asado); don't confuse it with `index`'s
  one-card-per-asado view or try to reuse one query for both. Includes
  both IDs (`participation_id`, `asado_id`), the coordinates, and every
  frozen weight alongside its category name — it's meant to be the
  complete, auditable export of everything a participation's `points`
  was derived from. Paginated on-screen (`?page=`, `BASE_ASADOS_PAGE_SIZE`
  = 100/page) — but `/base-asados/csv` deliberately ignores pagination
  and always exports every row; if you ever add filters to this page,
  remember to decide explicitly whether the CSV should respect them or
  keep exporting everything. **On-screen `<th>` labels are abbreviated**
  ("Peso Tipo Carne" → "Peso T.Carne", "Latitud" → "Lat.", etc., in
  `base_asados.html`) purely to cut how much this 21-column table has
  to scroll sideways — completely independent from
  `base_asados_csv()`'s own header row, which keeps the full,
  unabbreviated names; if you add a column, decide the on-screen label
  and the CSV header separately, they're two different lists on
  purpose. **Tipo Carne and Ubicación TRUNCATE with an ellipsis
  (`.truncate-cell`/`.truncate-cell-wide` in style.css), they never
  wrap** — these are the two columns that can genuinely run long
  (multiple selected meat types; a full Nominatim address), and an
  earlier version let them wrap onto multiple lines instead, which made
  whichever row had a long value visibly TALLER than every other row —
  breaking the "one row = one line" spreadsheet look this table already
  relies on everywhere else (`white-space: nowrap` on every other
  column, sticky `overflow-y` header, etc.). The truncation lives on an
  inner `<span>` with its own `title="..."` (the full value, shown on
  hover — a plain browser tooltip, no JS), not on the `<td>` itself:
  `max-width`/`text-overflow: ellipsis` on a bare table cell only
  reliably truncates under `table-layout: fixed` (which would need
  every OTHER column to also get an explicit width to look right);
  wrapping the text in its own `display: inline-block` span sidesteps
  that and works regardless of the table's layout algorithm.
- `/base-asados/csv` (`base_asados_csv`) — same rows as above, streamed
  back as a downloadable CSV (UTF-8 with a BOM prefix, so accented
  characters open correctly in Excel on Windows)
- `/export/base-asados.csv` (`base_asados_csv_export`) — the SAME CSV,
  gated by `?token=` instead of login (see its own section below) —
  meant for Google Sheets' `IMPORTDATA()`, as the bridge to Looker
  Studio
- `/config` (`config_page`) — "Configuración" page; every logged-in
  user can edit their own `name`/password here (`POST /config/profile`)
- `/config/users/create`, `/config/users/<id>/delete` — admin-only
  (see `admin_required` in `app.py`), lets an admin manage accounts
  from the browser instead of only via `manage.py create-user`
- `/actividad` (`activity_log_page`) — "Registro de Actividad": who
  created/edited/deleted which asado, and when. Visible to every
  logged-in user, not admin-only — see the "Activity log" section below
- `/ubicaciones` (`locations_page`), `/ubicaciones/create`,
  `/ubicaciones/<id>/edit` (any logged-in user), `/ubicaciones/<id>/delete`
  (admin-only) — manage the reusable pool of saved locations; see the
  "Recurring locations" section below
- `/resumen` (`resumen_page`) — "Resumen": the ranking (leader,
  positions, "Ver la temporada" replay), the headline tiles, and the
  standings table, ONE ROW PER USER, folded under "Tabla completa".
  Filters by `?year=`/`?semester=` and sorts by `?sort=`/`?dir=`; see
  the "Resumen" sections below
- `/perfil`, `/perfil/<member_id>` (`own_profile`, `member_profile`)
  — a person's profile: points, level, badges, history. See "Perfil
  (#34)" below. `/usuario/<id>` (`user_profile`) only redirects there
- `/fotos/firma` (`fotos_firma`, POST, JSON), `/asado/<id>/fotos`
  (`add_fotos_route`, POST), `/asado/<id>/fotos/<foto_id>/delete`
  (`delete_foto_route`, POST: uploader or admin) — the photo Galería;
  see "Fotos (#28)" below
- `/wrapped` (`wrapped_page`) — "Brasa Wrapped": the June/December
  summary as full-screen cards, open 30 days a year twice; redirects
  home the rest of the time. See "Brasa Wrapped (#39)" below
- `/cortes` (`cortes_page`) — "Cortes de Vacuno": a read-only
  reference list of the individual beef cuts, plus the non-beef icon
  legend. Touches no database at all (everything it shows comes from
  `config.py`). See "Cortes de vacuno" below
- `/herramientas` (`herramientas_page`) — "Herramientas": a page of
  cards, one per tool; today only the Calculadora
- `/calculadora` (`calculadora_page`) — "Calculadora de Asado": how
  much to buy for a group. Also touches no database. See "Calculadora
  de Asado" below
- `/backoffice/...` (the `backoffice` blueprint, backoffice.py) — the
  STAFF-only backoffice: Puntos (the scoring weights), Registro. 404
  for everyone who isn't staff. See "The backoffice" below

Data model (`schema.sql`): `users` ← `participations` → `asados` ←
`asado_tipo_carne`, all classic many-to-many junction tables. `users`
has a `role` column (`admin`/`normal`) gating the `/config/users/*`
routes, and a `name` column (display name, e.g. "Don Nicola") separate
from the login `username`. `participations.points` is calculated once
at insert time and frozen — it is never recalculated if weights/formula
change later, so historical entries keep whatever points they were
awarded under the rules at the time.

### Project layout, manage.py and the migration runner (Dec 2026)
The root used to hold ~35 files: every module, nine terminal scripts,
seven migrations, two schemas and the cow tools side by side. Session 2
of the architecture review (decided with the user) sorted them:

```
app.py            the Flask app. STAYS in the root: PythonAnywhere's WSGI
                  file does chdir + `from app import app`, so moving it
                  would mean editing the server's WSGI file
manage.py         every terminal job, as subcommands
brasa/            the app's own modules (accounts, config, asado_record,
                  standings, ...); brasa/commands/ is what manage.py runs
migrations/       mNNN_*.py, one per schema change; engine.py; the runner
                  in __init__.py; archive/ for the one-time v2.0 conversion
db/               schema.sql, accounts_schema.sql
tools/cow/        vaca_svg.svg + build_cow_partial.py + check_cow_svg.py
templates/ static/ docs/   unchanged
```
The DATA files stay exactly where they were (accounts.db, groups/,
backups/, secret_key.txt, cloudinary.txt, asados.db): they're found
relative to the working folder, which the WSGI file sets, so the server
needed no change. Files that ship WITH the code (the two schemas) are
found from `brasa.DB_DIR` (built from `__file__`) instead, because the
smoke test chdir()s into a temp folder.

- **Imports are `from brasa import X`** (or `from brasa.X import ...`).
  Run everything from the repo root (`python manage.py ...`,
  `python app.py`); the cow tools add the root to `sys.path` themselves.
- **manage.py is thin**: argparse, then a call into a function that
  lives with its logic (`brasa/commands/*.py`, `brasa.backup_db`,
  `migrations`). Imports are lazy, so `--help` never opens a database.
  The smoke test calls `manage.main([...])` directly.
- **A migration is a numbered FILE, not a list entry.** The runner
  (`migrations/__init__.py`) discovers `mNNN_*.py`, refuses two with
  one number, and runs them in order; each declares `NAME`, `TARGET`
  ("groups" or "accounts") and `main(database)`. So README, WORKFLOW 7.2
  and the release skill no longer carry a list that can drift: the
  deploy is `python3 manage.py backup`, `git pull`,
  `python3 manage.py migrate`, Reload. `release_check.py` checks the
  numbering (unique, no gaps) instead of the old lists.
- **`migrations/engine.py` holds what every migration does** (backup or
  refuse, `connect_existing`, pending steps only in ONE transaction,
  foreign-key check, row counts of every table before/after, integrity
  check, the verdict). A migration only lists STEPS (`sql`, or `run`
  for a data fill) plus optional `refuse`/`fills`/`summary`. m002 keeps
  its own body (the locations rebuild); it was already applied
  everywhere, so it wasn't rewritten. **Never edit a shipped migration**
  beyond comments; a new change is a new number.
- **Two branches, two migrations**: both may pick the same number. The
  one merged later is renumbered; the release check catches a clash.
- **The first deploy after this change** pulls onto a server without
  manage.py, so that once its backup step is the old
  `python3 brasa/backup_db.py`. README and WORKFLOW 7.2 say so.
- Tested in smoke-test section 21 (numbering, every migration's
  interface, an old-shaped copy migrated twice, stop-at-first-failure,
  manage.py's commands); `--real-copy` runs `migrations.run_all()` on
  its copies.

### Groups — one database FILE per group (v2.0)
One site hosts several groups, each a completely separate competition.
The layout:

```
accounts.db              accounts (logins), asado_groups, memberships   <- accounts_schema.sql
groups/<slug>.db         the full schema.sql schema, one file per group
```

**Isolation is by file, not by filter — that's the whole design.** The
alternative (one database, a `group_id` column on every table, `WHERE
group_id = ?` on every query) was considered and rejected: one missed
filter in any of this file's dozens of queries would silently show one
group's asados, names or addresses to another, and nothing would
error. With a file per group, `get_db()` opens exactly one group's
file per request, so a query can't reach another group's rows no
matter how it's written. It also meant every existing query, the
points maths, Resumen, the cow and the CSV export stayed untouched.
The known cost: anything that genuinely spans groups (a cross-group
ranking, one asado counting in two groups) needs to open several files
and is awkward. The user's answer when asked what "shared" will mean
was "people in several groups", which this design covers cleanly — if
cross-group DATA ever becomes a goal, re-weigh this before building it.

**Account vs. member — two different things, deliberately.** An
ACCOUNT (accounts.db) is "can log in": username + password. A MEMBER
(a row in the group's own `users` table) is "part of this group's
competition": display name, role, colour, and what every
participation/activity-log/location row points at. A MEMBERSHIP links
one to the other (`member_id` = that group's `users.id`). Members
stayed inside each group file because those foreign keys only work
within one SQLite file — moving `users` out would have turned every one
into decoration. Consequences:
- **Name and role are per group; the password is per login.**
  `/config/profile` writes the name to the group file and the password
  to accounts.db.
- `users.username` in a group file is a display COPY (Base de Asados
  and the admin table show it); usernames can't be changed, so it
  can't drift. `users.password_hash` there is legacy and always `''`
  — kept rather than dropped so old and new group files have one
  identical schema. Never read it; always write `''`.
- `memberships.member_id` can't be a real FK (different file), so
  `load_logged_in_user()` treats a membership whose member row is
  missing as "no group" — never as "whoever has that id now".

**`g.user_id` is the MEMBER id, and it's what every route means by
"the logged-in user".** The session holds only `account_id` (renamed
from v1's `user_id` on purpose, so old cookies are simply logged out).
`load_logged_in_user()` resolves account → membership → group → member
on every request and fills `g.account_id`, `g.user_id`, `g.name`,
`g.role`, `g.group`. Use `g.user_id` wherever v1 code read
`session["user_id"]`; templates use `g.user_id` too.

**`current_group()` is the only way a route asks "which group?"**, and
`accounts.resolve_membership()` is the only place that decides it. The
rule today is "one account, one group" (the user's explicit call for
now), enforced in code, NOT in the schema — memberships already allows
an account in several groups, so lifting the rule later is a code
change, not a migration (SQLite can't drop a UNIQUE constraint without
a table rebuild). When multi-group lands, only the code filling
`g.group` changes. **The trap to remember then:** if the chosen group
lives in the SESSION, a form open in one tab can be submitted after the
user switches group in another, saving into the wrong group. Either put
the group in the URL (`/g/<slug>/...` via Flask's
`url_value_preprocessor`/`url_defaults`, so templates barely change)
or carry the group in every POST form and verify it. Today there is
nothing to switch, so the hazard doesn't exist yet.

**`use_group()`, never a bare `g.group = ...`.** It closes an
already-open connection to a DIFFERENT group's file first. The export
route needs it: a logged-in user's request already has their own
group open when a token names another one, and without the close
`get_db()` would keep returning the first group's connection.

**The slug is a security boundary.** It names the file
(`group_db_path()` → `groups/<slug>.db`), so `SLUG_PATTERN` allows only
lowercase letters, digits and single hyphens, checked every time a path
is built — not only at creation. No request ever supplies a filename;
paths only come from registry rows. The filename isn't stored as its
own column either, so the registry and the filesystem can't disagree.
Slugs never change; names do (`manage.py rename-group`).

**Usernames are unique site-wide, case-insensitively** (`COLLATE
NOCASE` on `accounts.username`) — one login page means "Nico" in one
group and "nico" in another would be indistinguishable to a human.

**Admin is per group.** `admin_required` checks `g.role`, which comes
from the current group's file, so an admin of one group has no powers
elsewhere. `create_user_route`/`delete_user_route` work only on the
current group's file — a member id from another group simply isn't in
it. Creating groups is done from the terminal (`manage.py create-group`), and
terminal access IS the site-owner role. The one site-wide flag is
**staff** (`accounts.is_staff`, Dec 2026), which opens the backoffice
and is itself granted only from the terminal - see "The backoffice"
below. It is NOT a superadmin: it gives no powers inside any group.

**Writes that span both files.** The app can't share one transaction
between `g.db` and `g.accounts_db`, so `create_member_account()` /
`delete_member_account()` (accounts.py) commit step by step and UNDO
earlier steps if a later one fails. The order is chosen so a crash
mid-way leaves only harmless leftovers (an account with no membership
can't get past login; a member with no account just can't log in).
`migrations/archive/to_groups.py` CAN use one transaction — it ATTACHes
accounts.db to the group file's connection, and a single COMMIT is
atomic across both, but only in rollback-journal mode, which it forces
(SQLite's cross-file atomicity does NOT hold in WAL mode).

**`connect_existing()` refuses to create a missing file** (SQLite URI
`mode=rw`). Plain `sqlite3.connect()` silently creates an empty file;
with one file per group, a typo, a missing migration or the wrong
working directory would have meant someone's asados quietly saved into
a stray empty "group". Use it for every app-side and script-side open
of an existing database. Only `manage.py create-group` and
`migrations/archive/to_groups.py` create files, and both check first
that the file doesn't exist.

**Every script that touches data now has to say which group, or
cover all of them.** `manage.py migrate` runs each migration on EVERY
registered group (or on accounts.db, per its `TARGET`); `manage.py
backup` covers accounts.db + every group; `create-user` and `seed`
take a slug — the seed command has no default at all, since its v1
default was "the only, real database". The REGISTRY (not a listing of
`groups/`) is the authority on what counts as a group — a stray file
in that folder must never be migrated or backed up as if it were one,
and a registered group whose file is missing is an error, not a skip.

**Checklist for new code:**
- A new table in group data → `db/schema.sql` + a new numbered
  migration in `migrations/` (`TARGET = "groups"`: `manage.py migrate`
  runs it on every group), and `migrations/archive/to_groups.py`'s
  `GROUP_TABLES` if it has an `id` column worth verifying.
- A new table about logins/groups → `db/accounts_schema.sql`, which must
  stay `IF NOT EXISTS` throughout and never DROP anything (and a
  migration with `TARGET = "accounts"`).
- A new route → it gets its data through `get_db()`, never by opening
  a file itself. A route without login (like the export) must call
  `use_group()` with a group it resolved itself.
- A new terminal job → a function in `brasa/commands/` (or wherever its
  logic lives) plus a subcommand in `manage.py`, never a new script in
  the root. Never `import app`; use `brasa.accounts`' helpers (and
  `brasa.asado_record` to write asados).
- A new child table of `asados` → add it to `asado_record.CHILD_TABLES`
  (the smoke test checks that tuple against db/schema.sql's foreign keys).

**Not built yet, on purpose:** web-based group creation, invitations,
one login in several groups, per-group scoring weights (every group
uses the same weights, from the backoffice — the user's call for now). If per-group
weights come, they must stay frozen at save time, and the FORMULA must
never become editable from the browser: it runs through `eval()`,
which is only safe because only the developer edits it.

### The backoffice — staff change the scoring weights; the formula stays in code
A separate, staff-only "site" at `/backoffice` (backoffice.py, a Flask
blueprint, + `templates/backoffice/`), decided with the user in a design
session (grilling, Dec 2026). Decision and rejected options:
`docs/adr/0004-scoring-settings-live-in-the-database.md`; words
(Backoffice, Staff, Categoría, Retirada) in GLOSSARY.md. Built in three
PRs: (1) this base + Puntos + Registro, (2) Cortes (cut codes, the
drawing's regions, apto parrilla, destacado, section), (3) the
Calculadora's parameters. A fourth section, **Perfil** (the profile's
levels and badges), was added after #34 landed; see "Perfil (#34)".

- **The weights live in accounts.db's `categorias`**, one row per option
  of each variable (`carne`/`coccion`/`superficie`/`local`/`rol`), with
  `peso`, and for Tipo de Carne `icono` and `abre_cortes` (was
  `CATEGORIAS_CON_DESPIECE`). **config.py no longer has any weight** -
  a second copy would be a trap; the starting values are recorded once,
  as history, in `m006_add_backoffice.py` (also what a fresh install
  is seeded with, via `manage.py create-group`). The FORMULA stays in
  config.py (`evaluate_formula()`): eval() is only safe because a
  developer writes it. Global, not per group.
- **`ajustes.py` is the one place they're read and changed.**
  `cargar_puntos(accounts_db)` gives a `Puntos` snapshot (options,
  weights, `calcular_puntos()` - what config.py's `calculate_points()`
  was). app.py reads it ONCE per request (`current_puntos()`), and
  `asado_record.create/update(db, data, actor, puntos)` take it as an
  argument, so one save freezes weights from one moment. Scripts and
  the smoke test load it the same way.
- **Retired, never deleted, never renamed (yet).** An option's name is
  the exact text stored in every group's asados. A retired one
  (`activa = 0`) leaves the forms for NEW asados; an asado that already
  has it keeps showing it, offers it (marked "(retirado)") and saves
  with it at its last weight. `asado_record._validate()` enforces it:
  active, or already on this asado (`ya_tenia`). Every variable keeps
  at least one active option.
- **Two steps, every change**: Revisar (old -> new, nothing written) ->
  Confirmar. The confirmation page re-posts the same form; `guardar()`
  works the changes out AGAIN against the database as it is then, so
  two staff can't silently undo each other. One `ajustes_registro` row
  per changed field (who, when, old -> new); no restore button. Weights:
  0 to 10, max 2 decimals, comma or point (`parse_peso`, Decimal-based).
- **Staff** (`accounts.is_staff`): site-wide, granted only by
  `manage.py staff <user> on|off`; `staff-create` makes a
  groupless backoffice-only login, which logs straight in there.
  `load_logged_in_user()` sets `g.staff` BEFORE the group steps and
  apart from `g.username` (which group pages read as "logged in to a
  group"). The way in: a link on Configuración (not the navbar - that
  would move its breakpoint) and the URL. **Everyone else gets 404**,
  anonymous included - not 403, not a login redirect.
- **Look**: own layout (`backoffice/base.html`, not base.html), Nogal
  header (`--color-backoffice`) with the Cuero B, Cuero for the current
  section, 900px column, tables scroll sideways on a phone. Spanish.
- **Each environment has its own settings** (local vs live accounts.db).
  Real changes are made on the live site.
- **Deploy**: `m006_add_backoffice.py` is the first migration on
  accounts.db, not the groups (`TARGET = "accounts"`, so the smoke
  test's real-copy run aims it there). Before Reload, as always.
- **Gotcha hit building it**: a `.visually-hidden` label (position:
  absolute) inside a sideways-scrolling table escaped the wrapper and
  widened the whole page on a phone; `.bo-check` is `position:
  relative` for that. The browser sweep caught it.
- Tested in smoke-test section 16 (404s, staff commands, two-step save,
  every weight rule, retire/reactivate/add, the change reaching the next
  save but never a stored point, the log, the migration on an old
  accounts.db); proven to fail when the staff check or the retired rule
  is removed. The other sections read weights through
  `settings_as_config()`, never config.py.

### Calculadora de Asado — a planning aid, its numbers in one block
`/calculadora` answers "how much do we buy?": kilos of meat split by
type, plus charcoal, bread, drinks, salads and salt, from the guests
(men / women / children), plated lunch or picoteo, charcoal or gas, and
the meats ticked. `calculadora.py` + `templates/calculadora.html`.

- **Every number is in the PARÁMETROS block at the top of
  `calculadora.py`**; the maths below it only reads those names. The
  user plans to replace version 1's numbers with the group's own, so
  that edit must stay one block in one file - same idea as config.py's
  FORMULA. If a new parameter is added, put it in that block and make
  the page's "Cómo se calcula" line read it too (it's built from the
  parameters so it can't go stale).
- **Version 1's numbers are Corrales del Sur's** (a Chilean butcher's
  public calculator): rules and the places its prose disagrees with
  its code are in `docs/research/corralesdelsur-calculadora-de-asado.md`.
  That page has no licence: the rules were re-implemented from scratch,
  none of its JavaScript or wording was copied, and the page credits it
  in a note. Its shop layer (products, prices, cart) was left out.
- **Server-side, a GET form**: the maths runs in Python, never also in
  JS (same reason as `/api/points`), and a result is a URL you can send
  to the group. The − / + buttons are the only JavaScript; they change
  the number box and nothing else, and are hidden until the script
  runs. A hidden `calcular=1` tells "first visit" (show defaults) from
  "submitted with every meat unticked" (count as vacuno alone).
- **`leer_entrada()` never raises and never echoes**: counts are
  clamped to 0..MAX_PERSONAS, unknown choices fall back to defaults,
  unknown meats are dropped. Only dictionary keys reach the page.
- **Nothing is saved and nothing scores.** It doesn't read the group's
  asados either; using the group's own history as parameters (e.g. its
  real kg per person) would be a deliberate next step.
- **Reached from Herramientas** (`/herramientas`, a navbar link since
  Dec 2026): a page of tool cards, today just this one, so the next
  tool needs no new navbar link (and no re-measured breakpoint). It
  used to be a button on the home page; that button was removed. Quantities are Besley in Burdeo; option chips
  follow BRAND.md's active state (Burdeo border and text on Burdeo
  claro) plus a check icon; every control is 44px tall at any width.
- Tested in smoke-test section 15 (worked examples for every rule,
  malformed URLs, the page), proven to fail when a parameter changes;
  `/calculadora` is in the `--browser` sweep.

### Tipo de Carne is multi-select — a junction table, not a CSV string
An asado can have more than one Tipo de Carne (minimum one) — e.g. both
"Cordero" and "Pollo" at the same event — via `asado_tipo_carne`
(`asado_id`, `tipo_carne`, `tipo_carne_weight`), the same many-to-many
pattern `participations` already uses for users, not a comma-joined
string crammed into `asados.tipo_carne` (that column doesn't exist
anymore). This was a deliberate choice over string concatenation: it
lets each selected type's own weight be FROZEN individually (see the
frozen-weights note above), so Base de Asados can show the complete
picture of what was chosen, not just the final number.

**Only the highest-weight selected type counts toward points — multiple
types never stack or average.** `config.py`'s `get_shared_weights()`
takes a LIST of Tipo de Carne now (not a single string) and returns
`max()` of their weights as `"carne"`; the FORMULA itself is completely
unchanged, still just one `carne` variable. `asados.tipo_carne_weight`
stores that single winning max (parallel to `coccion_weight`/etc.,
still one column, still what actually feeds the formula) — while
`asado_tipo_carne` stores every selected type's OWN individual frozen
weight, so a later look at an old asado can show e.g. "Cordero (1.0),
Pollo (0.3)" and it's obvious *why* Cordero won, not just that it did.

**Participants replace wholesale on edit, same as before — now Tipo de
Carne does too.** `edit_asado()` deletes all of an asado's
`asado_tipo_carne` rows and re-inserts fresh ones from the submitted
form, exactly mirroring how it already handles `participations`. The
`_asado_form.html` UI enforces a MINIMUM of one selected type (the ✕
remove button hides itself once only one row is left — see
`updateTipoCarneRemoveButtons()`), unlike participants, which are
allowed to go down to zero.

**Base de Asados / CSV concatenate multiple types with `"; "`
(semicolon), not a comma.** `BASE_ASADOS_QUERY` does the joining AT THE
SQL LEVEL, via a `GROUP_CONCAT` subquery aggregated per `asado_id` and
then LEFT JOINed onto the per-participation rows — so `base_asados.html`
and the CSV export both just print `row["tipo_carne"]` with zero Python
string-joining logic of their own, automatically staying in sync. A
comma was deliberately avoided even though `csv.writer` would quote it
correctly (RFC 4180) — a comma sitting inside one CSV field still reads
ambiguously to a human just glancing at the raw text, and semicolon
avoids that entirely. `index.html`'s cards and `view_asado.html`'s
read-only summary do their own equivalent "; ".join(...) in Python,
since those aren't reading from `BASE_ASADOS_QUERY`.

### Cortes de vacuno — a second dimension under Tipo de Carne, and it never scores
Under the Tipo de Carne category sits a finer one: the individual beef
cuts ("Lomo Vetado", "Punta de Ganso", ...), stored in `asado_cortes`
and picked from a dropdown that appears on the asado form only when a
category in `CATEGORIAS_CON_DESPIECE` is selected. There's also a
standalone reference page at `/cortes`. The plumbing shipped in 1.6.0
and the clickable cow diagram in 1.7.0, completing the "Cow View"
backlog idea; the drawing was then redrawn in 1.7.3 to 31 regions.

**Cuts are DESCRIPTIVE ONLY, and two separate files are built to keep
them that way.** `config.py` puts them below a "NON-SCORING DATA BELOW
THIS LINE" banner, physically separated from the `*_WEIGHTS` dicts;
`schema.sql`'s `asado_cortes` table deliberately has **no
`corte_weight` column**, where `asado_tipo_carne` has one. That missing
column is the point — there is no number sitting there for a future
edit to start reading. Adding fifty cuts to `CORTES_VACUNO` leaves
every stored `points` value byte-identical, and there's a test that
posts the same asado twice (with cuts and without) and asserts every
weight and every participant's points come out the same. If cuts should
ever score, that's a deliberate new decision with its own migration.

**The cut names are CHILEAN, and that is not incidental.** This was
checked against the group's own 239 asado titles before picking any:
Punta de Ganso (9), Lomo (9), Picana (7), Malaya (5), Punta Picana (4),
Palanca (3), Lomo Liso (3), Plateada (3), Lomo Vetado (2), Asado de
Tira (2), Tapabarriga (2), Sobrecostilla (2), Abastero, Posta, Filete,
Punta Paleta. These are *not* Argentine ("Bife de Chorizo", "Tapa de
Asado") and *not* US ("Ribeye", "Brisket") — the butchery boundaries
genuinely differ, not just the labels. **Don't "helpfully" swap in a
standard cut chart found online**: almost every one is US or Argentine,
and it would be wrong for these users. Relatedly, when the diagram gets
drawn it will have to be hand-authored — there is no Chilean beef-cuts
SVG on Wikimedia Commons, and the nearest South American one
(`Beef cuts Brazil.svg`) is CC BY-SA 3.0, whose share-alike would put a
copyleft file into this otherwise unlicensed public repo.

**Only `"Corte de Vacuno (Lomo, Tira, Vacío)"` opens the picker, and
that's a scoping call worth revisiting.** `"Bifes Vacuno o similar"` is
actually the group's MOST-used category (117 of 247 recorded types,
47%, vs. 86 for Corte de Vacuno) and is beef from the same animal, so
the picker currently stays hidden for the most common selection.
`CATEGORIAS_CON_DESPIECE` is a **list** precisely so reversing this is
a one-line edit with zero code or schema impact.

**Non-beef categories get an emoji + caption, not sourced icon files.**
Eight images would mean eight licence checks and a set that doesn't
look like a set; emoji cost nothing. (Since 2.1.0 the INTERFACE uses Lucide line icons
instead of emoji - see "UI refresh (2.1.0)"; the meat emoji stay
because they're content, not chrome.) But emoji render differently across platforms
and several of these are ambiguous alone (🍖 vs 🥩 vs 🐖), so **the
glyph never appears without its label** — same rule as the per-user
colour dots never replacing a name.

**One picker per form, not one per Tipo de Carne row.** Repeating it
per row would put two pickers on screen with no way to tell which owned
what — and `asado_cortes` is keyed to the ASADO, so a per-row picker
would have nowhere separate to store its answer anyway. The whole strip
(`#meat-visual`) is flex + `flex-wrap`, which is what makes the icons
sit BESIDE the picker on desktop and wrap underneath on a phone with no
media query.

**Hiding the picker uses `.hidden`, never `.remove()`.** The chosen
cuts live in hidden inputs inside it; removing the element would
silently discard them when someone switches category to check something
and switches back. The SERVER is what actually decides — 
`asado_record._clean_cortes()` drops cuts entirely if the submission
isn't beef after all. Same "friendly client, authoritative server" layering
as the duplicate-participant check.

**Each chip contains its own hidden input**, so what's on screen and
what gets submitted are physically the same thing — remove the chip and
the input goes with it. Server-rendered chips (edit mode) and
JS-created ones use identical markup, so one remove function handles
both.

**The delete had to learn about the new table.** Children are
deleted before the parent because `PRAGMA foreign_keys = ON` — miss
that and the first admin to delete an asado with cuts gets a 500, in a
route the feature otherwise never touches. Since 2.1.0 the list of
child tables lives in ONE place, `asado_record.CHILD_TABLES`, used by
both delete and the edit's wholesale replace, and the smoke test
compares it against schema.sql's foreign keys.

**Rollout order on PythonAnywhere is load-bearing**: backup →
`git pull` → `python3 m001_add_cortes.py` → **then** Reload. Reload
first and the new code runs against a database with no `asado_cortes`,
so every asado page throws "no such table" until the migration catches
up. Pulling doesn't restart the app, so the old code keeps serving
safely in between. The live database is a different file on a different
disk — **the migration must be run in both places; there is no sync.**
README.md has the full checklist with what the output should look like.

**Run the migration on EVERY deploy, not only when you think a release
needs one.** It's additive and idempotent — against an
already-migrated database it changes nothing and prints "was ALREADY
present". Making it unconditional removes the one judgement call in the
whole procedure, and that call is the dangerous one: skipping a
migration that WAS needed breaks every asado page the moment you
Reload, while running one that wasn't needed costs a second. Verified
against both states (a copy with the table dropped, and a copy that
already had it) before this was written down — both come out with every
existing table's row count untouched.

**The cow itself is a hand-drawn Inkscape file, and the repo holds
BOTH halves.** `vaca_svg.svg` is the source artwork (31 named regions,
one per cut); `build_cow_partial.py` converts it into
`templates/_cow_svg.html`, which is generated and must never be edited
by hand. Editing the drawing is: open the .svg in Inkscape, change it,
save, re-run the build script. The conversion does four things, each
load-bearing:

- **`id="filete"` becomes `data-corte="filete"`.** ids must be unique
  per document; if this partial were ever included twice, duplicate
  ids would break `getElementById` and `#id` selectors *silently*,
  picking whichever came first. `data-*` has no such rule, and gives
  one CSS rule (`[data-corte]`) covering all 31 regions.
- **The inline `style="fill:#782121"` is stripped.** An inline style
  beats any stylesheet rule that isn't `!important` — leaving it would
  make hover and selection impossible, which is the whole point.
- **`width`/`height` in mm are dropped, `viewBox` is kept** — the mm
  sizes would pin the drawing to one physical size.
- **Coordinates are rounded to 3 decimals**, trimming ~20% off a file
  that gets inlined into every asado form. 3 and not 2 because the
  path data is mostly RELATIVE commands, where rounding error
  accumulates along the path rather than cancelling out.

**`_cow_svg.html` (generated) and `_cow_diagram.html` (hand-written)
are deliberately separate files.** The generated one is markup only;
the wrapper, caption and all the interaction live in the hand-written
one, which includes it. That way redrawing the cow can never clobber
the behaviour, and changing the behaviour never means hand-patching 31
generated `<path>` elements. **Include `_cow_diagram.html`, never
`_cow_svg.html` directly**, and only once per page.

**The diagram knows nothing about the asado form.** It exposes exactly
two globals — `window.onCorteToggled` (the includer assigns a function
to be told a region was tapped) and `window.paintCowSelection(names)`
(the includer calls it to say what's currently selected) — and stops
there. That's what lets one drawing serve both the form, where a tap
adds a chip, and `/cortes`, where a tap just shows you which cut is
which. `/cortes` never assigns the hook, so the diagram falls back to
latching a highlight locally.

**The chips are the state; the diagram is a VIEW of it.** Every change
— tapping a region, picking from the dropdown, removing a chip — goes
through `repaintCow()`, which re-reads the hidden inputs and repaints
from scratch, rather than each path toggling the highlight itself.
Three input routes converging on one repaint is what stops them
drifting out of sync.

**Regions share the body's exact fill and are told apart by their
STROKE, not by shade.** The first version filled them a different
brown from the silhouette, which made the cow look blotchy rather than
divided and left hover/selection competing with an already-patterned
background. Every real despiece chart is one solid animal with the
cuts ruled onto it; matching that means the only colour anywhere on
the drawing is the cut you're pointing at. Selected state is BOTH a
brighter fill and a light outline — not a third shade of red — since
hover and selected would otherwise be two similar reds telling two
different stories. Same "never rely on colour alone" rule as the
per-user colour dots.

**Since Brasa (3.0.0) the cow is a burgundy animal** with the cuts
ruled on in Pergamino, a lighter burgundy on hover, and selected cuts
filled Cuero Crudo with a Nogal outline (Cuero on Burdeo is one of
BRAND.md's approved pairs, and the same colour marks the current page
in the navbar). On the old dark theme it was a wood-brown animal that
hovered to burgundy; a pale animal on the cream page would barely show.

**The regions are deliberately NOT focusable.** 31 tab stops would be
a miserable way through this form and would buy nothing: the dropdown
beside the diagram offers every cut, *including the five with no
region drawn*, so keyboard and screen-reader users already have a
complete and better path. The diagram is a visual shortcut, not the
only way in — which is also why the caption is a fixed strip rather
than a cursor-following tooltip (**there is no hover on a phone**, and
`getBoundingClientRect()` returns 0 inside `view_asado.html`'s
`display: none` edit form).

**The cut list is stored anatomically and displayed alphabetically,
on purpose.** `config.py` keeps the cuts front-to-back with butcher's-
chart section comments, which is what makes that file checkable
against the drawing; `cortes_alfabeticos()` in app.py sorts them for
the picker and the reference page, because anatomical order is useless
for finding a cut whose name you already know. Reordering the config
list therefore moves nothing on screen. The sort strips accents first
so "Entraña" files under E — Python's default string sort compares raw
code points and would put every accented letter after the whole
unaccented alphabet.

**The cow and the non-beef icons share ONE frame** (`.meat-visual`),
with the cut dropdown and chips below a divider inside it. The icons
were originally a sibling of the cow's bordered box, which left them
floating outside it, reading as though they belonged to whatever came
next in the form rather than to the same "what's on the grill?"
question. `#cow-holder` is `flex: 0 1 460px` — sized to the drawing
and NOT allowed to grow, because letting it grow pushed the icons to
the frame's far right edge: still technically beside the cow, but
reading as two unrelated things in opposite corners. On a phone the
icons wrap underneath instead, via `flex-wrap` and no media query.

**Detail pages carry a "← Volver" link, top right** (`.page-header` +
`.back-link` on `view_asado.html`; the old profile page had one too,
until the profile became its own destination in #34). The navbar
already has "Inicio", but it reads as global navigation; arriving on a
page you clicked INTO, the thing you want is "done here, take me
back", and that belongs beside what you were looking at — the same
reasoning that put a duplicate "Añadir Asado" button on the home page.
It is a plain link to `index`, **never `history.back()`**: browser
history could point at a filtered list, another profile, or the form
you just submitted, so "Volver" would mean something different every
time. `view_asado.html`'s old bottom-of-page "Volver al listado" link
was removed when this landed — three routes home on one page is noise.

**Two conversion bugs the 1.7.3 redraw exposed, both of which failed
SILENTLY and are worth knowing before touching `build_cow_partial.py`:**

- **`display:none` paths must be skipped, not stripped.** The script
  removes the drawing's inline styles so the app's CSS can own the
  colours — and `display:none` lives in that same attribute, so
  stripping it RESURRECTS a hidden path as a visible one. The 1.7.3
  file carried two hidden leftovers (`path20`, `path25`); without the
  skip they'd have come through as extra silhouette blobs sitting on
  the cow. `check_cow_svg.py` now reports hidden shapes too, and treats
  a hidden shape that IS a known cut as an error rather than a note —
  that's the case where someone hid a real region by accident.
- **The layer offset can live on the GROUP or on the PATH, and the
  same file can contain both.** In 1.7.3 the outline carries it on its
  layer while the meat mass carries it on the path element itself. An
  earlier version of the script only read the group's, which silently
  dropped the offset and rendered that shape tens of units away from
  the rest of the cow. `effective_transform()` now composes both, outer
  first — which is exactly what the source file's nesting meant.

**Testing gotcha, hit for real when Malaya was added: a region's
BOUNDING-BOX CENTRE is often inside a different region.** These shapes
are concave and interlocking, so `page.hover('[data-corte="malaya"]')`
failed with "sobrecostilla intercepts pointer events" — Playwright
aims at the centre of the box by default, and Malaya's box centre sits
in its neighbour. That is a targeting problem in the test, not a
reachability problem for a user. To drive a region in a test, ask the
browser where it actually answers (walk the bounding box calling
`document.elementFromPoint(x, y)` until it returns the element) and
click *that* point. The same sweep, run over the whole diagram, is
also how to check nothing has become unreachable after a redraw —
tally what `elementFromPoint` returns across the SVG's area and look
for a region with zero hits. Every region currently has between ~575
and ~4000 clickable pixels at the 460px desktop size.

**Overlaps resolve by DOCUMENT ORDER, not by z-index.** SVG has no
z-index; whatever is painted later sits on top. `build_cow_partial.py`
preserves the drawing's own order, so if a redraw ever makes a region
hard to hit, the fix is to move it later in the Inkscape layer stack,
not to add CSS.

**ONE cut has no region and that is not a bug** — `CORTES_VACUNO`
maps Coludas to `None` and it stays fully selectable from the
dropdown; the dropdown is the complete list, the diagram is a visual
shortcut into it. It's deliberately not deleted: `asado_cortes` stores
the display NAME as text, so anything already recorded as "Coludas" on
the live site keeps rendering correctly and stays re-pickable.

**The 1.7.3 redraw is the worked example of how cheap an artwork
change is.** It added regions for the four cuts that previously had
none (Asado Carnicero, Entraña, Estomaguillo, Posta Negra), split
Palanca and Estomaguillo into separate regions where one shape had
covered both, dropped Coludas, renamed every id from `lomo_vetado` to
`Lomo_Vetado` style, and re-tiled the torso over a new "meat mass"
shape. On the app side that was: re-point the slugs in `CORTES_VACUNO`,
run `check_cow_svg.py`, run `build_cow_partial.py`. **No route, no
template, no CSS, and no schema changed.** That is the whole reason the
artwork is kept as source with a build step rather than hand-maintained
as a partial.

**The drawing has TWO silhouette paths, not one** — the outline (head,
legs, tail, body) and a separate "meat mass" covering just the torso
that the cut regions tile over. Both are non-interactive and share the
`.cow-body` style, so wherever the cuts don't perfectly cover the mass
the seam is invisible. Anything in the file whose id isn't a known cut
slug is treated as silhouette, so adding another such shape needs no
code change.

**The slugs are the drawing's own element ids, copied verbatim** —
Title_Case, underscores and all. Matching the artwork exactly means it
can be reopened and re-exported without anyone remembering a renaming
step, and a mismatch here fails silently: the region simply never
lights up. `check_cow_svg.py` exists to catch exactly that class of
problem before the drawing is wired in.

Two consequences of "verbatim" worth not tidying away. The ids are
Title_Case because the 1.7.3 drawing made them so, not for any reason
in this codebase — don't normalise them. And **`Entra__a` is Entraña
with the ñ mangled**: Inkscape strips non-ASCII from object ids, and
the two-byte UTF-8 ñ became two underscores. It's ugly but stable, and
the DISPLAY name in `CORTES_VACUNO` is still a proper "Entraña", so
nothing user-facing shows the mangling. Renaming that one object in
Inkscape to an ASCII `Entrana` and updating the slug together would be
a fine tidy-up; changing it in `config.py` alone would break the
region.

**The individual weights that fed into `points` are frozen too, not
just the final number.** `asados.tipo_carne_weight`/`coccion_weight`/
`superficie_weight`/`local_weight` (shared by every participant of that
asado) and `participations.rol_weight` (per participant) are looked up
from `config.py` and stored at creation time via `get_shared_weights()`
and `get_rol_weight()` — two small helpers `calculate_points()` itself
also calls internally, so the lookup logic exists in exactly one place.
Without this, a later edit to a weight in `config.py` would leave old
entries' stored `points` correct but with no record of *what weight*
produced them (the category names stored on `asados`/`participations`
alone aren't enough once `config.py` has moved on). If you add a new
scored variable to the formula, freeze its weight the same way.

Deleting a user from `/config` is blocked if they have any
`participations` rows — `schema.sql` has no `ON DELETE CASCADE`, so an
allowed delete would silently orphan those rows (they'd just vanish
from that asado's participant list via the `INNER JOIN`, not error).
An admin is also blocked from deleting their own account, to avoid a
UI-only lockout. `get_db()` also runs `PRAGMA foreign_keys = ON` on
every connection (SQLite doesn't enforce declared `FOREIGN KEY`
constraints unless told to; since v2.0 that happens inside
`accounts.connect_existing()`) as a backstop behind that manual check —
don't remove this pragma, it's the only thing making the `FOREIGN KEY`
lines in `schema.sql` do anything at all. A successful delete removes
the member row, their membership, and their LOGIN too unless it's in
another group (`accounts.delete_member_account()`).

**Display name vs. login username**: every user-facing view (home page
participant list, `view_asado.html`, the participant picker in
`new_asado.html`, the navbar) shows `users.name` (e.g. "Don Nicola"),
never `users.username` (e.g. "nico") — `username` is only shown on the
admin user-management table in `/config`, where the login handle
itself is the relevant piece of information. Keep this split when
adding new views: `name` for anything a group member reads, `username`
only where you're specifically talking about the login credential.

### asado_record.py — the ONE place an asado is written (v2.1.0)
Before 2.1.0, saving an asado was written out three times: in
`new_asado()`, in `edit_asado()` (line for line, with the comments
thinned out), and in `manage.py seed`, which had already drifted
(no cortes, no activity log). Adding one child table meant touching
about seven places. Found by `/mattpocock-skills:improve-codebase-architecture`;
the refactor was proven behaviour-preserving with a differential run
(the same 18 creates/edits/deletes through HTTP against the old and new
code produced identical tables, activity log and redirects).

**The interface:** `read_form(form) -> AsadoInput`, then
`create(db, data, actor) -> id`, `update(db, asado_id, data, actor)`,
`delete(db, asado_id, actor)`. Each validates, writes the asado and all
its child rows with frozen weights, writes the activity log in the same
transaction, handles "Guardar esta ubicación", and COMMITS — or raises
`AsadoInvalid` (a Spanish message for `?error=`) / `AsadoNotFound`
having written nothing. `Actor(user_id, name)` is who did it
(`current_actor()` in app.py builds it from `g`; the seed script passes
`user_id=None`).

**What stays in the routes, on purpose:** the one-shot form token
(about HTTP double-submits, not about what makes an asado valid), CSRF,
`@admin_required` on delete, redirects/rendering, and the backup after
commit (it must never make a save look failed).

**`CHILD_TABLES` is the one list of an asado's child tables** — used by
`delete()` and by `update()`'s wholesale replace. The smoke test
compares it to schema.sql's foreign keys, so a forgotten new child
table fails a check instead of 500-ing the first admin who deletes.

**Server-side validation was added here (2.1.0), and it's new
behaviour:** before, only "no duplicate participant" was enforced; now
also nombre, a real ISO date, at least one Tipo de Carne, every
category/rol/corte known to config.py, numeric participant ids. Each
of those had been accepted before and silently scored (an empty Tipo de
Carne list or an unknown category got weight 1 via `.get(..., 1)` /
`max(..., default=1)`), or given a 400/500. Checked against the real
data first: every stored value was already a known config.py value.
Kept on purpose: a participant id that isn't a member is SKIPPED, not
an error (only possible with a tampered form). If config.py ever
RENAMES a category, editing an old asado that still has the old name
will now be refused — re-import or migrate the stored values in the
same change.

**Tests:** the module is tested directly in `smoke_test.py` section 10
(no HTTP, no HTML scraping) — the first test surface in this app that
isn't the web. Put new asado rules there.

### The home page's calendar — a month grid between the summary and the list (#5)
`build_calendar()` + `parse_mes()` in app.py, `templates/_calendar.html`
(included once, by index.html). Home page order is now: messages, "N
asados esperan confirmación", Resumen del Grupo, **Calendario**, Listado
de Asados (+ filters, cards, pagination). Decided with the user in a
design session; each choice below was theirs or explicitly agreed.

**Server-rendered, no JavaScript, no library.** The month arrows are
plain links with `?mes=YYYY-MM` (default: the current month by
`asado_record.today()`, Chile's date). Same reasoning as Resumen's
server-side sorting: no second implementation in JS, a month is a URL
you can bookmark, and the back button works. `parse_mes()` never
raises; anything malformed shows the current month, and only its
normalised "YYYY-MM" is ever printed back (tested with markup in
`?mes=`). The arrow links end in `#calendario` so the reload lands on
the calendar, not the page top.

**Monday-first weeks, Spanish names** (`DIAS_SEMANA`, `formatting.month_name()`),
via the standard library's `calendar.Calendar(firstweekday=0)`
(imported as `pycalendar`). The grid runs from the Monday on or before
the 1st to the Sunday on or after the last day; neighbouring-month days
are shown dimmed, WITH their asados. One query covers the whole visible
range (never one per day).

**Independent of the list's filters, but each carries the other.** The
calendar shows whatever `?mes=` says, whatever the filters are. Its links
(`cal_url()` macro) keep every list filter and the page; the filter form
(hidden `mes`), "Limpiar filtros" and pagination keep `?mes=`, but only
when a month was explicitly chosen (`selected_mes`), so URLs without a
month are exactly what they were before the calendar. **If you add a
list filter, add it to `cal_url()` too**, or changing month will drop it.

**Two layouts from one piece of data, switched by CSS at 480px**: a
7-column `<table>` on desktop/tablet (a real table, so screen readers
announce each day's weekday column); on a phone an agenda list of the
month's asados ("Sáb 14 · Nombre"), since seven ~40px columns can't hold
a name. Each day has a quiet "+" linking to `/asado/new?date=YYYY-MM-DD`,
its own target apart from the asado names so you never create when you
meant to open. `new_asado()` accepts `?date=` only if
`date.fromisoformat()` accepts it, otherwise ignores it (nothing from
the URL is echoed). The form's save button reads "Planificar Asado"
straight away for a future prefilled date, because the server works out
the initial label from it too, not only the JS.

**Follow-ups the user asked for after using it:**
- **Collapsible, open on every load**: a native `<details open>` (no JS,
  keyboard-accessible). The summary row is the heading plus an
  "Ocultar / Mostrar" pill (a chevron alone wasn't noticeable). Nothing
  remembers a folded state, on purpose ("start open"). Links can't go in
  the `<summary>` (clicking them would also toggle it), so the controls
  sit below it.
- **Month and year browse separately**: "‹ Noviembre ›  ‹ 2026 ›". The
  year arrows go to the same month a year away (`prev_year_mes` /
  `next_year_mes`); the month arrows still roll over the year.
- **A dot per participant** before each asado's name, in their
  `user_color()`, so the month shows at a glance who has been to what.
  The dots sit INLINE inside the name's box, so dots + name together
  stop at two lines (the user's rule), then "...".
- **Every day the same height (100px)**: a busy day's list scrolls
  inside it (`max-height` on `.calendar-asados`, since `height` on a
  table cell is only a minimum), and a "3 asados" count beside the
  number says there's more, because a scrollbar is often invisible until
  hovered. Change the cell height and the list's `max-height` together
  (the comment there has the sum), or rows stop being equal. One extra batched
  query in `build_calendar()`. Names go in the tooltip and in
  visually-hidden text (a dot never stands alone); the "Resumen del
  Grupo" cards just above act as the colour key.

**Planned / Por confirmar asados** (#17) are dashed in their day AND
carry their word underneath, never the border alone. Names get two lines
(line-clamp) then "...", with the full name in a `title` tooltip. Today
is outlined in cream (not gold, which is reserved), with its number bold.
On touch screens (`pointer: coarse`) the "+" grows to 34px and stays
visible (there's no hover to reveal it), and the agenda links get 44px rows.

Tested in smoke-test section 13: `parse_mes()` against malformed input,
grid shape (7 days, Monday first, all days present, year-boundary
prev/next), asados on the right day including neighbouring-month days,
the agenda holding only this month, the links in both directions, the
"+" prefill and its rejection of bad dates. Proven to fail when weeks
start on Sunday or the arrows drop the filters. `--real-copy` also opens
the calendar on the real data's first month, an empty month and a
garbage `?mes=`.

### Planned vs confirmed asados — future asados count only once confirmed (#17)
Terms in `GLOSSARY.md`; the decision and its rejected alternatives in
`docs/adr/0001-planned-asados-score-on-confirmation.md`. Built ahead of
the calendar (#5), which lets people add asados in advance.

**One rule, decided on every save** (`asado_record.status_for()`): an
asado last saved on or after its date is `confirmado`, otherwise
`planificado`. That covers every case without a special branch: a new
asado dated today or earlier is confirmed at once; a future one is
planned; saving a planned one once its date has come CONFIRMS it (there
is no separate "confirm" action in the code, just a save); moving a
confirmed one to the future makes it planned again. Status is never read
from the form, so a tampered request can't confirm early (tested).
**"Por confirmar" is not stored**: it's a planned asado whose date has
arrived (`asado_record.estado()`), because it changes at midnight with
nobody saving anything.

**"Today" is Chile's date** (`asado_record.today()`, America/Santiago),
never the server's UTC clock or `date.today()`, which on PythonAnywhere
would let an asado be confirmed hours early. Windows without the
`tzdata` package falls back to a fixed UTC-4, which can only make
"today" start late, never early. Use `asado_record.today()` for any new
"has this date arrived?" question.

**Every query that ADDS UP points or counts asados must include
`ONLY_CONFIRMED`** (app.py): Resumen's table, chart and year filter,
the home summary cards, a profile's tiles, ranking and monthly chart,
and the CSV export (`BASE_ASADOS_CSV_QUERY`). Pages that LIST asados
show planned ones too, labelled with `_estado.html`'s `estado_badge`:
the home cards (dashed border, muted points under "Participantes ·
puntos estimados"), the asado page, Base de Asados (a new Estado column
right after Fecha, so 22 columns now) and the profile history. **A new
aggregate that forgets the condition silently counts plans as points**;
smoke-test section 11 compares every total before and after adding a
planned asado, and was proven to fail when the condition is removed.

**The CSV export leaves planned asados out instead of adding an Estado
column**, because Google Sheets / Looker Studio read the CSV by column
position; a new column would shift everything after it.

**Planned asados still store points**, as estimates: confirming is a
save, and every save re-freezes weights and points from the current
`config.py` (an edit is a freezing moment). So the stored points are
final exactly when the asado becomes confirmed, which is what "points
are calculated when it's confirmed" means here. The form's preview says
"Puntos estimados (se calculan al confirmar)" for a future date, and the
save button relabels itself as the date is typed (`submit_labels()` in
app.py: Añadir / Planificar / Confirmar / Guardar Cambios).

**Confirmations in the activity log are edits with an "Estado:
Planificado → Confirmado" change**, shown on /actividad as "X confirmó
el asado". `activity_log.action` has a CHECK allowing only
create/edit/delete, and a fourth value would need a table rebuild.
`update()` returns `(old_status, new_status)`; `edit_asado()` uses it
for the message and to back up on confirmation (`backup_current_group()`,
the same non-fatal backup as `new_asado()`).

**Overdue plans are surfaced, never auto-resolved**: the home page lists
"N asados esperan confirmación" at the top, independent of the filters.
Nothing confirms or deletes an asado automatically.

**Rollout**: `m004_add_asado_status.py` adds `asados.status` (DEFAULT
`'confirmado'`) and marks anything dated after today `'planificado'`,
printing how many. Once the column exists it never re-marks anything
(the app owns it from then on). Run it before Reload like every
migration. `smoke_test.py --real-copy` now runs every README deploy
migration on its copies first, so a branch that adds a column tests
against databases shaped the way the deploy will leave them.

**Found along the way, fixed in the same change:** on a phone the home
cards' participant rows had a 1px Rol column (measured `208px 1px 72px`
at 375px), so "Asador" printed on top of the points on every card since
2.1.0. A grid grows a capped track (`minmax(0, 13rem)`) to its cap before
an `fr` track gets anything. The `@media (max-width: 480px)` rule now
lets the name flex instead.

### Fotos (#28) — photos on Cloudinary, uploaded straight from the phone
Decided with the user in a design session; the storage choice and its
rejected alternatives are `docs/adr/0003-photos-live-on-cloudinary.md`,
the words (Foto, Galería, Portada) are in `GLOSSARY.md`.

**The files live on Cloudinary, the database only knows their ids**
(`asado_fotos.public_id`). PythonAnywhere's free 512 MB is shared with
code, databases and backups. **The bytes never touch our server**: the
browser shrinks the photo (`_foto_picker.html`, ~2000px JPEG, which
also DROPS EXIF - the GPS location phones embed), asks `/fotos/firma`
for a signature, uploads straight to Cloudinary, and submits only
Cloudinary's reply. `fotos.read_uploads()` checks Cloudinary's own
signature on that reply (SHA-1 over public_id+version with our secret)
and that the id is inside this group's folder - so a tampered form
can't attach a photo that wasn't uploaded to our account, or one from
another group. A browser that can't decode the file (HEIC on a
computer) uploads the original; the signed incoming transformation
(`c_limit,h_2000,w_2000`) shrinks it on arrival and drops its metadata.

**Load-bearing details:**
- **`asado_fotos` is in `CHILD_TABLES` but NOT in `REPLACED_ON_EDIT`**
  (asado_record.py). `update()` wholesale-replaces the tables the FORM
  carries; the form doesn't carry photos, so putting them in that list
  would delete every photo on the next edit. Smoke test section 14
  checks it, and was proven to fail when the split is undone.
- **We choose each photo's `public_id`** (`brasa/<env>/<group>/<random>`)
  and sign it, rather than sending a `folder`: newer Cloudinary accounts
  ("dynamic folders") don't put the folder into the name, which would
  break the folder check. One signature = one photo.
- **Filed per GROUP, not per asado**: photos picked on the new-asado
  form upload before the asado exists. `<env>` is `live` when
  `PYTHONANYWHERE_DOMAIN` is set, `dev` otherwise, so PC testing never
  mixes with real photos.
- **Deleting never waits on Cloudinary.** The row goes first (commit),
  then `delete_photo_files()` tries the file, best effort. Leftovers -
  and photos uploaded on a form that was never saved - are what
  `python manage.py cleanup-fotos` lists (`--delete` to remove; it skips
  anything under 24h old and only sees its own environment's folders).
- **No Cloudinary SDK**: signing and the delete are stdlib (hashlib,
  urllib), so `requirements.txt` is still just Flask. The one network
  call goes through `fotos._http`, which the smoke test replaces - it
  never talks to the real Cloudinary; `--browser` plays Cloudinary with
  Playwright's request routing and checks the upload really is shrunk
  and GPS-free.
- **Credentials: `cloudinary.txt`** (gitignored, one per machine:
  `cloud_name`, `api_key`, `api_secret`). Without it photos switch off:
  no buttons, existing photos say they can't be shown, nothing breaks.
- **Activity log**: an edit with ONE change, `Fotos: <before> -> <after>`
  (the action CHECK allows only create/edit/delete); `/actividad` words
  it "añadió N fotos" / "eliminó una foto". Photos picked on the
  create form are part of the "creó el asado" entry.
- **Display**: the Galería (`_galeria.html`) is outside the edit form,
  a grid of `<button>` tiles opening a native `<dialog>` viewer
  (swipe, arrow keys, Esc). The member's name in "Subida por ..." goes
  in via `textContent` only. Home cards show the Portada (first photo,
  lowest id) via `<picture>`: a square on the right on a computer, a
  120px strip under the title at <=480px; `loading="lazy"`, one batched
  query for the page. The noted alternative layout for phones (a small
  square at the bottom) is in #28.
- **Limits**: `fotos.MAX_FOTOS_POR_ASADO` = 30, enforced on save (the
  page reads the same constant). Any member adds; the uploader or an
  admin deletes (`delete_foto_route`, 403 otherwise).
- **Not built, on purpose**: choosing a cover, captions, private
  (signed) delivery URLs - a photo's URL is unguessable but public.
  Photos are not in `brasa/backup_db.py`'s backups (the ids are).

### Standings (#14) — one module decides "who's ahead"; formatting.py writes it
**`standings.py` is the ONE place confirmed participations become a
ranked list of people.** Before it (Dec 2026 architecture review), four
pages each worked it out: Resumen's ranking, the Wrapped, the profile's
"Posición" and the home strip, with two copies of `competition_ranks()`,
a re-typed `ONLY_CONFIRMED`, a hard-coded "Asador", and a home strip
that compared UNrounded sums. The rules, decided with the owner:

- **Confirmed only**, always: a `standings.Period(year=, semester=,
  start=, end=)` builds the WHERE clause and always includes
  `ONLY_CONFIRMED`; callers never write that condition or splice SQL
  fragments. Values travel only as `?` parameters.
- **Totals rounded to 2 decimals before anything compares them.**
- **Ties SHARE a place, 1, 2, 2, 4** (`ranks()`, `place()`). Never
  broken by asados, account age or anything else (the owner's rule).
- **Listing order** (`listing_key()`): points, then display name
  IGNORING CAPITALS (`casefold()`), then the lower member id (who joined
  first). A neutral order, not a tie-break: tied people keep one place.
  Resumen's sortable table uses the same tail (`COLLATE NOCASE`, id).
- **"A cargo del fuego" = `config.FIRE_ROLE`**, counted as `fire`
  (Resumen's template still reads it as `asador`).

The interface: `load(db, period)` (the rows, oldest first: Resumen's
movement and replay need them), `table(rows)` (the entries), `totals(db,
period)`, `ranks()`, `place()`. Resumen builds its extras (gap,
movement, replay, leaders) on `table()`; `wrapped.ranking()` IS
`table()`; `profiles.group_stats()`/`position()` and
`build_group_summary()` call it too. **A new page that shows who's
ahead asks this module; never write another `GROUP BY` + `ORDER BY
SUM(points)`.** Verified on a copy of the real data before merging:
every total and place identical on Resumen (five periods), the profile,
the Wrapped and the home strip. Tested in smoke-test section 19b (the
rules, periods, a hostile `year`, and every page agreeing).

**`formatting.py` is how numbers and dates are written**: one list of
Spanish months (`month_name(n, short=)`, lowercase; titles call
`.capitalize()`), `day_month`, `short_day`, `month_year`, `initials`,
and three number styles on purpose: `number(v, decimals)` ("1.234,5",
the Wrapped and its canvas), `compact(v)` ("4", "3,5", the Calculadora)
and `points(v)` (always 1 decimal, the profile). It replaced seven month
tables and two different `fmt_num()`s. The template filters `|points`,
`|day_month`, `|month_year`, `|initials` call it. Section 19c.

### Perfil (#34) — a person's profile: points, level, badges, history
`/perfil` (your own), `/perfil/<member_id>` (someone else in YOUR
group) and `/perfil?vista=grupo` (your own, exactly as others see it).
`profiles.py` computes everything (no Flask, tested directly in smoke-test
section 20), `badges.py` defines and computes the badges, `profile.html`
renders it. Replaced `/usuario/<id>`, which now only redirects (its
monthly chart and full history live on, folded, under "Todos sus
asados"). Designed by Augusto with the committee; the decisions:

- **No new points.** Totals are `SUM(participations.points)` over
  CONFIRMED asados only, like every other aggregate. "Puntos del mes"
  uses Chile's month (`asado_record.today()`).
- **Levels ("El camino del fuego") and badges live in accounts.db**
  (`niveles`, `insignias`), edited by staff at `/backoffice/perfil`
  (`ajustes_perfil.py`: read, two-step review/save, log - the same
  pattern as the weights; seeded by `m007_add_perfil_ajustes.py`,
  which also holds the starting values as history). Starting levels:
  0 / 10 / 25 / 50 / 100 points. Mind the scale: one asado gives AT
  MOST 1 point per person (~0.45 on average), so level 5 is 200+
  asados, on purpose. Points are shown with one decimal and a comma
  (`|points` filter). Totals are rounded to 2 decimals in
  `profiles.group_stats()` before anything compares them, so a float
  sum a hair under a threshold can't show one level too low.
- **"A cargo del fuego" = Rol `config.FIRE_ROLE`**
  ("Asador" only, not Co-parrillero).
- **Position: ties are SHARED (1, 2, 2, 4)**, the same rule as
  Resumen's ranking and the Wrapped (`profiles.position()` asks
  `standings.place()`: 1 + how many members have more points, at 2
  decimals; see "Standings (#14)"). The PR first broke
  ties by asados, then account age; the owner chose shared places when
  it was merged (Dec 2026), so a person shows the same place on Resumen
  and on their profile. Don't reintroduce a tie-break without asking.
- **Badges and levels are COMPUTED on every visit, never stored per
  person**: they can't drift from the asados. **So a settings change
  applies BACKWARDS at once** (unlike weights, which only reach the next
  save): lower a level and whoever already has the points is on it; the
  confirmation page says so. A badge is a (tipo, meta) pair: `tipo` (what
  it counts: asados, fire, cuts, places, photos, streak, tenure) is fixed
  in code (`ajustes_perfil.TIPOS`, and `badges.py` knows how to count
  each), `meta` is the goal; staff change name/meta/medal/icon and
  retire or add one, but can't change what an existing badge counts.
  All badge wording (rule, story, milestone) is BUILT from tipo + meta
  by `ajustes_perfil.regla/historia/hito`, word for word what the twelve
  hand-written badges said (checked when it was moved). Icons come from
  a fixed list (`ajustes_perfil.ICONOS`), each in `_icons.html`.
  `niveles.desde` is UNIQUE and SQLite checks that per statement, so
  `guardar()` parks changed thresholds on out-of-range values first
  (swapping two levels would collide otherwise; smoke-tested).
- **The "?" sheets** (beside the level, and beside "Insignias") explain
  how to go up and how to earn each badge, built by
  `profiles.help_sheets()` from the SAME settings the page uses, plus
  the Rol weights and the group's average points per asado ("≈ N
  asados" per level). The own-profile buttons read "Configuración" and
  "Perfil público" (the user's wording, Dec 2026). Each badge's date is the asado (or event)
  that completed it; rarity is the % of the group's members that have
  it. `compute_group()` computes the whole group (3 queries a member),
  needed for rarity - fine for friend-group sizes. A streak's progress
  is the run still ALIVE (last month is this or last month), never an
  old one; tenure badges with no arrival date show their rule, not a
  made-up "1 día". Timestamps (`created_at`, `added_at`) become Chile
  dates via `badges.timestamp_date()`, never by cutting the text.
- **Code in English, words in Spanish** (NALK's rule): module, function,
  class and CSS names are English (`profiles.py` - not `profile.py`,
  which would shadow the standard library's `profile`); the URL
  `/perfil` and everything a member reads stay Spanish.
- **"En Brasa desde" = the EARLIER of the account's `created_at` and
  the first confirmed asado.** `migrations/archive/to_groups.py` stamped every
  pre-v2.0 account with the migration date, so the account alone would
  say a 2024 veteran joined in Oct 2026 and delay their anniversary
  badges by years.
- **Never the username**: the profile shows `name` only, and the URL
  uses the member id, not the login (the "Display name vs. login
  username" rule). `profile_url(member_id)` (context processor) is the
  one place that builds a profile link; your own goes to `/perfil`.
- **Another group's member is a 404**, for free: `db` is one group's
  file, so the id simply isn't there. Same 404 for "doesn't exist".
- **"Ver como el grupo" is the SAME render path** with `is_own`
  False plus a banner, never a separate template that could drift.
- **Your name in the navbar is the link to your profile** (`/perfil`;
  the Herramientas change had already made it a link to `/usuario/<id>`,
  which now redirects here, so the 1202px breakpoint didn't move). It repeats `:visited`, like every link-styled component,
  and its "current" (Cuero) rule sits AFTER the `:visited` one: both are
  (0,2,0), so the later one wins (smoke-tested by source order, since
  `:visited` colours can't be read back).
- **Bottom sheets are native `<dialog>`s** (like the photo viewer):
  Esc, focus trap and the dim backdrop come free; ~15 lines of JS open
  them and close on a tap outside (`.sheet-body` fills the dialog, so
  a click whose target IS the dialog can only be the backdrop). The
  slide-up animation is off under `prefers-reduced-motion`. One dialog
  per badge, rendered by Jinja (no `innerHTML`).
- **Colours (BRAND.md updated):** Cobre is "earned" (progress bars,
  milestones, the bronze medal); `--brasa-cobre-oscuro` (#8A4F2C) is the
  cobre that can carry small text (position pill, "LO QUE VIENE").
  Verde stays good news only ("▲ este mes", first-time milestones).
  "Oro" medals are burgundy with a Cuero ring - no real gold (BRAND.md).
- **The "BRASA" on the cover is `brasa-logotipo-cuero.svg`** (copied
  byte-identical into `static/brand/`), never typed in a font.
- **Out of scope, each its own issue**: personal data and privacy with
  the cover's gear (#35), notification preferences (#36), the bottom
  navigation bar (#37). "Parrillero del mes" needs voting, which
  doesn't exist.

### Brasa Wrapped (#39) — the June/December summary, as full-screen cards
`wrapped.py` calculates everything (no Flask; tested directly in
smoke-test section 17), `/wrapped` (`wrapped_page`) renders
`templates/wrapped.html`, and `index()` adds a banner. Designed by
Augusto with the committee in the issue; the decisions below are theirs
and **not to change without asking**:

- **Two Wrapped a year.** June = 1st semester (Jan 1–Jun 30), December =
  the whole year. Each is visible **30 days, opening 7 days before its
  period ends** (23 Jun–22 Jul, 24 Dec–22 Jan). `current_window()`
  CALCULATES that from the period's last day; there's no list of dates.
  In the first 7 days the range is "1 ene – hoy" and grows each visit.
- **Live, no table, no migration.** Points are frozen in
  `participations.points`, so a finished period's numbers are stable.
  **Every query uses `ONLY_CONFIRMED`**, which now LIVES in
  asado_record.py (app.py re-exports it): wrapped.py can't import app.py,
  and a second copy of that text is exactly how a planned asado would
  start counting. A test adds a planned asado and checks nothing moves,
  proven to fail with the condition removed.
- **Rankings by `SUM(points)`, ties SHARED (1, 2, 2, 4)**, compared at 2
  decimals - `wrapped.ranking()` is `standings.table()` (see "Standings
  (#14)"); the Wrapped's own copy was deleted when #14 landed.
  Tied winners are all named, up to 3 ("A, B, C y 7 más": test data had
  ten cuts tied and the title became ten lines). Ties in the podium keep
  their shared medal and step height.
- **PRIVACY: never an address or coordinates.** People screenshot these
  cards. A place counts only if `asados.location` equals (after strip())
  the `address` of a saved place in `locations`, and only its `name` is
  shown. `load_period()` builds that map; it's the only door a place
  has onto a card. Tested: neither address string is in the page.
- **A card with no data is `None` and is dropped** in `build()`; the
  progress bars and "N de X" are built from what's left. < 3 confirmed
  asados (`MIN_ASADOS`) = one "Todavía faltan asados" card and no
  banner. A member with no asados in the period gets a closing card
  instead of the personal ones.
- **One clock per card.** wrapped.html's script runs ONE p (0→1, 1.8 s)
  per card; every moving element derives its own slice of it from
  `data-at`/`data-span`, and CSS reads `--p` (default 1 = final). So
  numbers and bars can't disagree, leaving a card snaps it to final, and
  "reduce motion", `?quieto=1` and no-JS all show the final state - the
  HTML the server printed. Without JS the cards stack, fully drawn.
- **Only the Boleta is shared, drawn by hand on a 1080×1920 `<canvas>`**,
  no library. It's drawn from the SAME dict the page prints (`|tojson`),
  after `document.fonts.load()` and the logo's `decode()`. The PNG is
  made AHEAD, when the Boleta card shows: phones (Safari) only allow
  `navigator.share()` straight from a tap, and drawing inside the tap
  can lose that. Cancelling the share sheet (AbortError) does nothing;
  no share sheet = download. Every FIGURE on the image (the total too)
  is Libre Franklin Bold: canvas can't ask for Besley's lining digits,
  and its old-style ones look uneven. The page itself keeps Besley.
- **The yunta is counted by member id**, never by name: display names
  aren't unique, and two "Tito"s would pool their asados. Ids become
  names only at the end (`top_ids()`); tested with two same-name members.
- **Numbers are formatted in Python** (`formatting.number`, "1.234,5") with a JS
  twin for the count-up, not `toLocaleString()`: browsers disagree on
  Spanish thousands grouping, and the page and image must match.
- **`WRAPPED_HOY=YYYY-MM-DD`** pretends today for the Wrapped only, on a
  PC only (ignored when `PYTHONANYWHERE_DOMAIN` is set), and the page
  says "Fecha simulada". Tests don't use it: they replace
  `wrapped.effective_today` (smoke_test's `wrapped_today()`), which also
  works for the browser tests' server thread.
- **`base.html` got four blocks** (`body_class`, `navbar`, `footer`,
  `extra_head`) so wrapped.html can go full screen and load its own
  stylesheet; every other page is unchanged.
- **The page's styles live in `static/wrapped.css`**, loaded only by
  wrapped.html (`extra_head`, same `?v={{ version }}` cache busting).
  Only the home BANNER's rules stay in style.css. wrapped.css has no
  `:root` and no hex; the smoke test's hex check covers every
  `static/*.css`, not just style.css.
- **Only BRAND.md's type tokens**: the big numbers are `--text-3xl`
  (40px Besley Black), their units `--text-l` (18px Besley Bold). No
  Wrapped-only size tokens.
- **Mind the colours**: Cuero only on Burdeo/Nogal cards; the medals are
  Cuero (1st, Nogal digit), Gris Ceniza (2nd) and Cobre (3rd, Pergamino
  digit); see-through tints are `color-mix()` of brand colours
  (`--wrapped-step`, `--wrapped-bar-muted`), never new hex.

### Edit/delete permissions, and the shared create/edit form
Any logged-in user can edit any asado (not just their own) — this was
an explicit product decision for a small trusted friend group, not an
oversight; don't add an "only your own entries" restriction to
`edit_asado()` without checking first. **Deleting is admin-only**
(`delete_asado()` is `@admin_required`), since it's destructive
(removes the asado AND every participant's points for it) and
irreversible — the asymmetry (open edit, gated delete) is deliberate.

`view_asado.html` shows a **read-only summary by default**, not the
edit form directly — an "Editar" button reveals the (already rendered,
just `.hidden`-classed) edit form in place via plain JS, no separate
route or page reload. This was a deliberate revision after first
building "the whole page is always an editable form": since editing is
open to every user, landing straight in an editable form on every
click-through risked turning a casual "let me check this asado" visit
into an accidental change. "Cancelar" inside the edit form is a plain
link back to the same `view_asado` URL (not a JS "hide" toggle) —
reloading is the simplest way to guarantee any unsaved, un-submitted
edits are discarded rather than lingering in the hidden DOM.

`templates/_asado_form.html` is the ONE place the create/edit form's
fields and live-points-preview JS exist — `new_asado.html` and
`view_asado.html` both `{% include %}` it, passing `asado`
(`None` for create, the existing row for edit) and
`existing_participants` (a list of `{user_id, rol}` dicts, empty for
create) to control prefilling. `app.py`'s `asado_form_context(db)`
builds the rest of the shared context (dropdown options, the `weights`
dict, `registered_users`) so both routes can't drift apart on that
either. **If you add a field to the asado form, add it to this one
partial** — don't hand-copy it into both templates.

**Editing recalculates and re-freezes weights/points from CURRENT
config.py values**, exactly like creating a new asado does — an edit
is treated as a new "freezing moment" (see the frozen-weights note
above). This means editing an old asado whose category text hasn't
changed can still change its stored points, if `config.py`'s weights
were tweaked since it was created — that's intentional: the numbers
shown right after a save should always match what the form says now.

**Participants are replaced wholesale on every edit**: `edit_asado()`
deletes ALL of that asado's `participations` rows, then re-inserts
fresh ones from the submitted form, rather than diffing which rows
changed. `participation_id` is therefore NOT a stable reference across
edits of the same asado's participant list — don't build a feature
(e.g. a permalink, or a comment thread) that assumes a `participation_id`
survives an edit.

**A user can't appear twice among an asado's participants.** One
person holding two Roles (or the same Role twice) at the same asado
doesn't mean anything — someone is either the Asador or they aren't —
so both `new_asado()` and `edit_asado()` reject the whole submission if
the same registered `user_id` shows up in more than one participant
row, checked BEFORE any database write (an early `return redirect(...)`
before the first `db.execute()` — nothing is written either way, so
failing fast just avoids wasted queries, not a rollback). Blank rows
("Elegir usuario..." left untouched) don't count as a duplicate — two
empty rows aren't the same as one user picked twice. Client-side,
`_asado_form.html`'s `updateParticipantUserOptions()` disables an
already-chosen user in every OTHER row's dropdown, so picking a
duplicate is normally impossible from the UI at all, not just caught
after the fact; a `submit` listener double-checks anyway (same
"friendly client check + real server check" layering this app already
uses for required fields, e.g. the location picker), since JS can be
disabled and a stale form can still get resubmitted. On rejection,
`new_asado()` redirects back to a blank form (losing what was typed —
matches this app's existing convention for POST validation failures,
e.g. `create_location()`); `edit_asado()` redirects to `view_asado`
instead, which is why it's checked before the `DELETE FROM
participations` a few lines down — the OLD participants must still be
intact if the route bails out.

### Decimal input accepts ',' as well as '.' — a real bug, not a nicety
This app's users are Spanish/Latin-American, where ',' is the everyday
decimal separator ("2,5 kg"). `<input type="number">` doesn't care: per
the HTML spec it only ever accepts '.' as the decimal separator,
regardless of the page's `lang`. Typing "2,5" into one doesn't show an
error — the comma keystroke is silently DROPPED, leaving "25" in the
field, ten times too large, and the browser reports it as perfectly
valid. Confirmed by actually typing it into a real Chromium instance
before this was fixed, not assumed from the spec alone.

**The fix has two layers, matching how this app already treats every
other required/validated field**: every hand-typed decimal input
(`_asado_form.html`'s Peso Total; `ubicaciones.html`'s Existing-row
Latitud/Longitud — the map-picker's OWN lat/lon inputs stay
`type="hidden"`, JS-filled, never hand-typed, so they were never at
risk) is `type="text" inputmode="decimal"` instead of `type="number"`,
which lets a typed comma actually reach the field instead of being
eaten before the page even sees it; a shared `normalizeDecimalInput()`
function then converts it to '.' live, so what's ON SCREEN always
matches what gets submitted (duplicated once per template rather than
shared — this app has no shared/common JS file, by design, matching
its no-build-step approach). `parse_decimal()` (in `asado_record.py`
since 2.1.0, imported by app.py) is the
SERVER-side backstop — a straight `.replace(",", ".")` before
`float()`, same technique the 1.0.0 historical CSV import already used
for the same reason — so a value reaches the database correctly parsed
regardless of whether it went through the JS at all (disabled JS, a
tampered request, anything). `people` (headcount) deliberately keeps
`type="number"` — nobody types a decimal into a headcount field, so
there's no comma-decimal risk there to fix.

**If you add a new hand-typed decimal field anywhere in this app**, it
needs all three: `type="text" inputmode="decimal"` (not `type="number"`),
the same `normalizeDecimalInput()` wired to its `input` event, and
`parse_decimal(request.form.get(field))` on the Python side instead of
`request.form.get(field, type=float)`. Skipping any one of the three
re-opens this exact bug for that one field.

### Automatic backups — on new_asado() and on confirming a planned asado (#17), not on other edits/deletes
`brasa/backup_db.py`'s `backup_database()` is called from `new_asado()`
right after `db.commit()`, so every new asado triggers a fresh, safe
copy of that GROUP's whole database into `backups/<slug>/` (gitignored,
next to `app.py`, never served by Flask since it isn't under
`static/`). One folder per group so each group's 14-day retention
prunes only its own snapshots; `python brasa/backup_db.py` (manual) also
covers `accounts.db`, into `backups/accounts/`. This
was a deliberate choice to mirror "autosaves whenever something
changes" (the user's own framing: "like Google Sheets") rather than a
scheduled/cron backup — cheaper in practice too, since it never backs
up when nothing changed.

**It uses `sqlite3.Connection.backup()`, not a plain file copy.** A
naive `shutil.copy()` of a SQLite file has no way to know if it's
mid-write; `backup()` is SQLite's own mechanism for taking a
consistent snapshot of a *live* database safely. Don't swap this for a
plain file copy to "simplify" it — that would reintroduce exactly the
corruption risk this was built to avoid.

**The backup call is wrapped in try/except** — a failed backup (full
disk, permissions, ...) must never prevent the user's asado from
saving or make the request look like it failed when it didn't. If you
add backup calls elsewhere, keep them non-fatal the same way.

**Scope gap, on purpose for now**: ordinary edits and `delete_asado()`
do NOT trigger a backup. `new_asado()` does (the user's original
request was "every time a new asado is added"), and since #17 so does
the edit that CONFIRMS a planned asado, the moment its points enter the
standings. Both call `backup_current_group()` in app.py (current group's
file, `backups/<slug>/`, never fatal). If a backup before other edits or
deletes is ever wanted, call it after those routes' save too.

**What this does and doesn't protect against**: rolling local backups
guard against bad data — an accidental edit, a bug, wanting to roll
back a day. They do NOT protect against losing the whole hosting
account/server, since backups live on the same disk as the live
database. Offsite copies (e.g. periodically pulling `backups/` down to
the user's Synology NAS) were discussed and intentionally deferred —
a manual step for now, not automated.

### Activity log — who created/edited/deleted which asado, and when
`activity_log.py` holds three write functions (`log_create`,
`log_edit`, `log_delete`) and one diff builder (`diff_asado`), called
from `asado_record.create()`/`update()`/`delete()` (reached from
`new_asado()`/`edit_asado()`/`delete_asado()`) **before** the
`db.commit()`, never after — a log entry and the
asado change it describes are written in the same transaction on
purpose, so one can never be saved without the other (unlike the
backup call in `new_asado()`, which deliberately runs AFTER commit —
see "Automatic backups" above for why that one's different).

**Scope, deliberately narrow for now**: only asado create/edit/delete
is logged. User-account management (`/config/users/*`) and profile
edits are NOT — this was an explicit scope call, not an oversight; ask
before extending it there.

**Every field that changed on an edit is recorded, not just the fact
that an edit happened** — `diff_asado()` compares the asado's row
*before* the update (fetched at the very top of `edit_asado()`, before
anything else runs) against what was just submitted, plus the
before/after Tipo de Carne list and before/after participant list
(each resolved to `"Nombre (Rol)"` strings), and returns only the
fields that actually differ. An edit that resubmits the form with
nothing really changed still gets ONE `activity_log` row (proof the
save happened) but zero `activity_log_changes` rows — don't read "no
changes listed" as "nothing was logged." `latitude`/`longitude` are
deliberately NOT diffed as their own fields (a pixel-level pin nudge
with the same typed address would just add noise); `location`'s text
already covers the meaningful case. Create/delete actions never get
diff rows at all — comparing a brand-new asado against "nothing", or
vice versa, isn't useful; the single `activity_log` row already says
who/what/when for those two.

**A separate `activity_log_changes` table, one row per changed field —
not a JSON blob column.** Same reasoning as `asado_tipo_carne` over a
concatenated string (see below): keeps every individual diff queryable
and consistent with how this app already avoids blob/string-packed
data.

**`user_id`/`asado_id` are real FOREIGN KEYs with `ON DELETE SET
NULL`, not `ON DELETE CASCADE` or a manual pre-delete block.** Deleting
a user account or an asado must NEVER be blocked just because old log
entries reference it — that would be a foot-gun no one would expect
("why can't I delete this asado, it doesn't even exist anymore?").
Unlike `delete_user_route`'s existing check (blocked if the user has
`participations`), a user or asado with ONLY activity-log history is
freely deletable; the FK just nulls the reference out automatically.
This is exactly why `activity_log` ALSO stores `actor_name`/
`asado_nombre`/`asado_date` as FROZEN plain text at write time (same
"freeze it" pattern as weights/points elsewhere in this app) — the log
entry stays fully readable ("Nico eliminó el asado 'Épico Junte'")
even after the user or asado it names is long gone.

**Visible to every logged-in user, not admin-gated** — `/actividad`
uses `@login_required`, not `@admin_required`. Deliberate: since ANY
user can already edit ANY asado (see "Edit/delete permissions" below),
this log is what makes that openness accountable to the group, not
something that itself needs restricting on top of it.

### Resumen — the standings table, and why its "Suma" columns don't add up
`/resumen` (`resumen_page` in app.py + `resumen.html`) is a
leaderboard: one row per user, aggregating every participation that
matches the filters.

**Mind the GRAIN — this app now has three different table shapes, and
they are not interchangeable.** `index` is one row per ASADO,
`base_asados` is one row per PARTICIPATION, `resumen` is one row per
USER (a `GROUP BY users.id` over participations). Don't try to reuse
`BASE_ASADOS_QUERY` here; it answers a different question.

**The five "Suma ..." columns are sums of frozen WEIGHTS, and they
deliberately do NOT decompose Puntos Totales.** They can't: `config.py`'s
`FORMULA` is `(0.6*carne + 0.4*coccion) * superficie * local * rol` —
multiplicative, so `superficie`/`local`/`rol` SCALE the result rather
than contributing any fixed, separable share of it. Summing them
answers "what KIND of asados has this person been at?" (a high Suma
Superficie means mostly parrilla rather than horno de barro), which is
genuinely useful, but it is not "where their points came from". Only
`SUM(participations.points)` is the real scored total. Someone looking
at five numeric columns sitting next to a total will reasonably assume
they add up to it, so **this is spelled out on the page itself**
(`.resumen-note`), not just in the code — if you add or rename a column
here, keep that note accurate.

**Sorting is server-side, via a whitelist dict — and that dict is a
security boundary, not a convenience.** SQL placeholders (`?`) work for
VALUES, never for identifiers or expressions, so the ORDER BY column
has to be concatenated into the query string. Concatenating the raw
`?sort=` param would be a textbook SQL injection hole.
`RESUMEN_SORT_COLUMNS` maps a URL key to one of nine hard-coded SQL
expressions, so only those nine can ever reach the database; anything
else falls back to the default. `?dir=` is likewise resolved to one of
two literals by an if/else. **Never interpolate either param directly**,
and route any new sortable column through the same dict. (Covered by
tests that fire `1; DROP TABLE users--` and friends at it.)

Sorting was kept server-side rather than done with a JS table-sorter
for the same reason `config.py`'s FORMULA is a single evaluated string:
a browser-side sorter would be a SECOND sorting implementation, with
its own text-vs-number comparison rules, free to disagree with the
server's. As a bonus, a sorted/filtered view is a plain bookmarkable
GET URL that works with the back button.

**Users with zero participations in the filtered period are omitted,
not shown as a row of zeros** — the `JOIN` does this naturally, and a
standings table listing people who weren't there is noise. Note this
means the row count changes with the filters.

The filter form carries the current `sort`/`dir` in hidden inputs, and
each header link carries the current `year`/`semester` — so changing
one control never silently resets the other. If you add a third
control, it needs to be carried in both directions too.

**(Superseded in 2.1.0: Resumen now uses `.container-resumen`, ONE
1180px width for the filters, table, note and chart, so their edges
line up; what follows is the history.) `.resumen-wrapper` capped the
table's width to 1180px inside the 1500px `.container-wide` tier** (10 short-value columns don't need the
same full width Base de Asados' 21 columns genuinely do) — and pairs
that `max-width` with `margin: 0 auto`. **The `margin: 0 auto` isn't
optional and was missed on the first pass**: `max-width` alone only
pulls in a block element's RIGHT edge; a block's default is to sit
flush against its container's left edge, so without the auto margins
the table sat pinned left with a lopsided empty gap on the right
instead of centered. Any time you cap a block narrower than its
container on this app's wide pages, centering needs both properties
together, not just the cap.

### Resumen's headline tiles — seven numbers, filtered by person (#1)
`build_resumen_kpis()`, `longest_streak()` and `_leaders()` in app.py,
the `.resumen-kpis` section of `resumen.html` (below the ranking since #25). Seven tiles,
the user's own list: Asados, Puntaje total, Puntaje promedio (per
participation), Cocción preferida, Día preferido, Días desde el último
asado, Mayor racha. Inspired by the group's old Looker Studio dashboard.

**Their ONE filter is a person** (`?persona=<member id>`, the user's
call): "Todos" by default (the whole group), or that person's numbers.
**They ignore the Año/Semestre filters** (which scope the ranking and
the table) and always cover the whole history; that's why they have
their own select, and the caption says so. `?persona=` is looked up in
the group's own members (only those with a confirmed participation are
offered); anything else silently means "Todos", like a bad `?sort=`.
Each of the page's two forms carries the other's values in hidden
inputs, and the header links carry `persona` too. **If you add a
control to either form, carry it in both directions.**

**Two grains, so two WHERE clauses.** `asado_where` picks ASADOS (for a
person: the asados they were at) and feeds Asados, Cocción, Día, the
last asado and the streak. `points_where` picks PARTICIPATIONS (for a
person: only their own rows) and feeds the two point tiles. Using the
asado clause for points would add up everyone's points at that
person's asados; smoke-test section 18 checks exactly that.

**Mayor racha** = the longest run of consecutive calendar days with at
least one confirmed asado (two asados on one day are one day). Shows
the most recent run of that length, its dates, and "N veces" when
several tie. Computed in plain Python (`longest_streak()`), not the SQL
"gaps and islands" trick, because the loop is far easier to read.
**Días desde el último asado** counts from `asado_record.today()`
(Chile), never the server's UTC date.

**Ties are shown, never broken** (`_leaders()`; "A / B" plus "cada uno ·
empate"); tied weekdays read Monday to Sunday, like the calendar
(`(dow + 6) % 7`, since SQLite's `%w` is Sunday-first and
`DIAS_SEMANA_SQLITE` is indexed in SQLite's order). Word values use
`.stat-tile-value-text`, one size down from the big number.
`.resumen-kpis .stat-tile` has a 140px basis so all seven fit one
desktop row at Resumen's 1180px.

Not in this issue, kept as ideas on the team's Trello: the old
dashboard's records page (a "muro de la fama"), "Puntaje Perfecto",
a per-person month heatmap (closer to issue #4) and a map of asados.
Tested in smoke-test section 18, against a group whose answers are
worked out by hand.

### Resumen's ranking — leader, positions and a replay (#25, #14)
`build_ranking()` in app.py (on top of `standings.py`), the top of
`resumen.html`, the "RESUMEN: THE RANKING" block in style.css. Designed
with the user (mockups compared with Strava's club leaderboard), then
checked line by line against BRAND.md - the user's rule: **nothing
against the brand guide**. Page order: Año/Semestre filters, leader,
Posiciones (+ replay), headline tiles (#1), "Tabla completa".

- **It follows the SAME Año/Semestre filters as the table**:
  `resumen_page()` builds ONE `standings.Period` and gives it to both, so
  the two can never disagree about the period. Default is still "Todos"
  (Histórico), as before.
- **Ties are SHARED: 1, 2, 2, 4** (`standings.ranks()`, comparing
  points rounded to 2 decimals so float noise can't split a tie). Tied
  people are LISTED alphabetically but show the same place. Since #14
  every page uses these rules: see "Standings (#14)".
- **The leader is a dark Nogal card** (`--color-surface-earned`), the
  user's choice. It relies on BRAND.md allowing Nogal as an app surface
  for EARNED highlights in small doses (changed in the same round, its
  own PR: the guide now sets rules, not page designs). On it: Pergamino
  text, the big number in Besley Black in Cuero, the "Líder" badge Nogal
  on Cuero, secondary text Ceniza. Never Burdeo on Nogal (1.4:1), which
  is why its links are Pergamino with their own `:visited` rule.
- **Medals**: Cuero / Ceniza / Cobre circles (`--color-medal-1/2/3`)
  with the Lucide `medal` icon and a Ceniza oscura ring, because Cuero
  and Ceniza alone are 1.3-1.5:1 on a light card. The icon's label says
  the place in words. Places 4+ carry a hidden icon (`.medal-none`) so
  the replay only switches a class.
- **Each row**: place, medal, colour dot + name, a bar (share of the
  leader's points, in the person's colour), points, the gap to the
  nearest person with MORE points ("a 0.34 pts de Ana", "Empate · ..."),
  and movement since the LAST ASADO (one asado, not one day) as a line
  icon + a word ("sube 2", "baja 1", "nuevo") - never green/red. With a
  single asado in the period there is no "before", so no movement shows.
- **The replay ("Ver la temporada") replaced the Plotly line chart.**
  Same story (who passed whom, and when) as bars that grow month by
  month and rows that change places. `race.frames[i][j]` is person j's
  running total at the end of month i, j in the final order; every month
  between the first and last asado gets a frame. The script ranks each
  frame with the same 1-2-2-4 rule and animates with FLIP (measure,
  reorder the `<li>`s, slide from the old spot). Rules from Apple's HIG
  that shaped it: **it never runs on page load**, only when asked; ~12 s
  whatever the period (0.25-0.9 s per month); calm `ease-out`, no
  bounce; with "reduce motion" the rows jump instead of sliding; the
  controls are 44px tall. Gap/movement lines are hidden (`visibility`,
  so heights don't jump) while a past month shows, since they describe
  today. The controls are `hidden` until the script runs (no JS, no
  dead buttons). "Hoy" puts back the server's exact numbers.
- **The full table is folded** in a `<details id="tabla">`; it starts
  open when the URL has `?sort=` and the header links end in `#tabla`,
  so sorting doesn't fold it shut on you.
- **No glass, no shadows**: an Apple "Liquid Glass" player was mocked
  up and dropped - BRAND.md says no gloss or premium effects.

Tested in smoke-test section 19 (a group whose answers are worked out
by hand: shared places, gaps, movement, "nuevo", month frames, the page)
and in the `--browser` sweep (play, pause, "Hoy" restores the server's
order, no JS errors).

### Resumen's chart (REMOVED in #25: history) — cumulative points, one step-line per user
**This chart is gone from `/resumen`; the ranking's replay replaced
it.** `build_resumen_chart_data()` was deleted with it. What follows is
kept because its palette notes still describe `USER_COLOR_PALETTE`, and
its Plotly lessons still apply to the profile chart.

Below the standings table, a Plotly line chart plots every user's
running point total across their whole history. Built following this
repo's `dataviz` skill (form → color → validate → marks → interaction →
accessibility → *look at it*), and every real decision below came out
of that procedure, not taste.

**Plotly, not Chart.js** — even though Chart.js was the library named
in the original roadmap notes. The deciding factor was the literal
feature list asked for: "movable, zoomable, or filtering by periods."
Plotly's date axis ships a `rangeslider` (a draggable mini-overview —
the "movable" part), scroll/pinch zoom plus box-zoom (the "zoomable"
part), and a `rangeselector` of preset buttons (3m/6m/1a/Todo — the
"filtering by periods" part) as built-in `layout` options on ANY
cartesian trace — no plugin, no separate date-adapter script. Chart.js
would have needed a zoom plugin AND a date adapter as two more CDN
scripts with their own version-compatibility matrix, for the same
three features. Loaded via jsdelivr's `plotly.js-cartesian-dist-min`
(Plotly's own smaller partial bundle — 2D line/scatter charts only, not
3D/maps/etc.), exact-version-pinned (`@2.35.2`) the same way Leaflet
already is in `_location_picker.html` — a pin never silently changes
behavior later, unlike Flatpickr's always-latest include on the home
page.

**The palette was REPLACED for Brasa (3.0.0).** It used to be the
dataviz skill's default dark-surface hues, validated on the walnut
cards; on the cream Pergamino page four of its eight slots fell under
3:1 (yellow and violet 2.6:1). The new eight (blue, orange, slate,
ochre, teal, violet, magenta, green - see the comment above
`USER_COLOR_PALETTE`) are darker and slightly earthy, every slot
>= 3.86:1 on Pergamino and >= 4.28:1 on Papel, none close to the brand
burgundy, and their ORDER was searched over every permutation to
maximise the worst NEIGHBOURING difference (ΔE >= 30 for normal,
deutan, protan and tritan vision) - the gate that matters for a line
chart or a list of swatches. Everyone's colour changed with it (agreed
with the user: nobody was attached to theirs). The dataviz validator
script isn't installed on the dev machine; the checks were run with a
small script (WCAG contrast + CIELAB distance under Machado 2009 CVD
simulation), and the smoke test's brand section keeps the 3:1 floor
enforced. Color still never stands alone anywhere it's used: the chart
backs it with a legend, a unified hover tooltip, AND direct end-of-line
name labels; the table/home-page swatches always sit directly beside
the person's name, never replacing
it. Colors are assigned by `get_user_color(user_id)` — `(user_id - 1)
% 8` into `USER_COLOR_PALETTE` (app.py, originally named for the chart
alone; see "One color per user, everywhere" below for why it's now
shared app-wide) — keyed to the stable, permanent `user_id`, never to
sort position or row index, so "color follows the entity, never its
rank" (deleting or adding a user never repaints anyone else's color).
Past 8 concurrent users the palette repeats; if this group ever grows
past that, re-run the validator rather than silently generating a 9th
hue.

**The line SHAPE is a step (`shape: 'hv'`), not a diagonal
interpolation** — this is the one place a chart's default rendering
would have been dishonest. A cumulative total is exactly flat between
two asados and jumps EXACTLY on the date of the next one; a straight
diagonal line between two points would visually claim points trickled
in continuously, which never happened. `'hv'` (horizontal-then-vertical)
draws the flat segment first and the jump precisely at the event's own
x, which is what actually happened.

**Every line is anchored to the same start (the group's earliest asado
date, value 0) and the same end (the group's latest asado date, at
each user's own latest total)** — `build_resumen_chart_data()` inserts
these synthetic endpoints when a user's own history doesn't already
touch them. This is what makes a late-joining or occasional participant
(Checo, currently) read as "flat, then rising" instead of a line that
simply starts mid-chart with no way to visually compare it to someone
who's been around since day one. It's honest, not misleading — their
real cumulative total on a date before their first asado genuinely
was zero.

**Deliberately INDEPENDENT of Resumen's own `?year=`/`?semester=`
filters** — `build_resumen_chart_data()` always queries the full
history, regardless of what's currently selected above the table. A
"cumulative total" sliced to a filtered period and restarted at 0
answers a much less useful question ("points scored only inside this
window"), and it would fight the chart's OWN interactive range control
— which is the actual, literal feature that was asked for — with a
second, different filtering mechanism above it. The standings table
answers "who's ahead THIS period"; the chart answers "how has everyone
trended over time," and its own pan/zoom/rangeselector is how a viewer
explores any period they want.

**Colliding end-labels merge into one combined label, they don't get
nudged apart** — the dataviz skill calls out vertically nudging
colliding labels as a real anti-pattern (it detaches them from their
lines and reads as noise). Two users finishing within ~3.5% of the
y-axis range of each other (currently "nicog"/"raul", 39.34 vs 38.38)
get ONE "Name, Name" annotation at their shared height instead of two
overlapping ones. This clustering is written generically (a sort +
threshold scan over final values), not hard-coded to whichever two
users happen to be close this month — the standings shift, and
whoever's close at the time gets merged automatically.

**Direct end-labels are DROPPED ENTIRELY below 600px viewport width**
(`isNarrow` in resumen.html), relying on the legend + hover tooltip
instead — the dataviz skill's own named fallback for exactly this
situation. This wasn't a stylistic call: a first pass tried to keep
the labels at every width, and on a ~300px-wide plot the label text,
the wrapped legend, and the rotated x-axis date ticks all visually
collided into unreadable overlapping text — caught by a Playwright
screenshot, not guessed at. Below 600px the right margin also
collapses (130px → 15px) to give the narrow plot that width back
instead of leaving an empty strip reserved for labels that no longer
render.

**The legend lives ABOVE the plot (`legend.y: 1.02, yanchor: 'bottom'`),
not below the rangeslider where it started** — this took two real
rounds to get right, both worth knowing before touching this chart
again:

- *Round 1*: the legend sat under the rangeslider (`legend.y: -0.22`),
  tuned by eyeballing one desktop screenshot and one 375px screenshot
  where it looked fine. It wasn't: measuring the actual DOM (
  `getBoundingClientRect()` on `.legend` vs `.rangeslider-container`)
  found a real **14px bounding-box overlap at every width from 320px
  to 1600px**, including the "clean-looking" desktop screenshot — text
  bounding boxes carry padding a screenshot doesn't make obvious, so a
  small overlap can measure as real while still rendering fine in one
  particular browser/font/DPI combination, and rendering visibly broken
  in another (which is exactly what happened — the person using the app
  saw it hide under the rangeslider on their own screen). Rather than
  keep hand-tuning a negative `y` against Plotly's rangeslider geometry
  (part fixed pixels, part a fraction of a fraction — genuinely hard to
  predict exactly from the docs alone), the legend was moved to the top
  margin band instead, where nothing else competed for the same space.
- *Round 2*: moving the legend up fixed the first problem and created a
  narrower one — below ~600px the 4 rangeselector buttons don't fit one
  row and wrap to two, and the FIRST fix for that (raising the legend's
  own `y` on narrow screens) pushed the legend literally above the
  buttons instead of staying below them, since a bigger Plotly `y`
  means higher on the page. The actual fix: leave `legend.y` FIXED at
  `1.02` regardless of width, and instead make `xaxis.rangeselector.y`
  bigger on narrow screens (`1.5` vs `1.2`) — the buttons move to make
  room for wrapping, the legend doesn't move at all.

**The lesson generalizes: verify chart chrome across a WIDTH SWEEP, not
2–3 sample breakpoints.** Both rounds above were caught by testing
every ~50–100px from 320px to 1600px (`getBoundingClientRect()` on
`.legend`, `.rangeselector`, `.rangeslider-container`, checking the gap
between each pair is a real, positive number, not just "not obviously
negative") — the second bug specifically only existed below 600px,
which a 320/768/1600-style spot check would have walked right past.
Also worth remembering while doing this: **resizing an already-loaded
page's viewport does NOT re-run this chart's own `isNarrow` logic** —
`isNarrow` and everything derived from it (margin, legend/rangeselector
positioning) are computed ONCE when the page's inline `<script>` first
runs. Plotly's `responsive: true` only reflows the existing SVG into
the new width; it does not re-execute the page's own script. A sweep
has to `page.goto()` fresh at each width, not `setViewportSize()` on a
page that's already loaded — the first sweep attempt got this wrong
and, ironically, "confirmed" the second bug was fixed when it hadn't
even been tested yet.

**Gotcha that also cost real iteration: rotated x-axis labels need
MORE vertical room than horizontal ones, not less.** The first mobile
pass assumed a narrower chart needs less container height (smaller
rangeslider, was the reasoning) and set it lower than desktop's — this
was backwards. A narrow plot forces Plotly to rotate the date tick
labels diagonally so they don't overlap each other, and rotated text
is taller. The mobile CSS height ended up the SAME as desktop's
(620px, `static/style.css`), with extra `margin.b` reserved in the
narrow-screen layout branch specifically for the rotated ticks.

**`#resumen-chart`'s CSS `height` is not optional plumbing** — Plotly's
`responsive: true` config re-flows the WIDTH on resize, but height
comes from whatever pixel height the container element actually has
at the moment `Plotly.newPlot()` runs, not from Plotly itself. The
height has to fit the WHOLE stack (rangeselector buttons, the plot,
x-axis labels, the rangeslider, the legend) or the chart chrome
overlaps or gets clipped — a real, named anti-pattern ("a chart
container whose fixed height excludes the axis band"), not a
theoretical one; the very first version of this chart hit it.

**Theme colors are read from the CSS custom properties at render
time** (`getComputedStyle(document.documentElement)`), not hard-coded
a second time in the chart's own JS — if the walnut palette in
`:root` is ever retuned, this chart follows automatically instead of
silently drifting out of sync, the same "one place decides" reasoning
`config.py`'s `FORMULA` already follows for the points math.

### One color per user, everywhere — not just the chart
`get_user_color(user_id)` in app.py (built on `USER_COLOR_PALETTE`,
the same categorical palette validated for the Resumen chart above) is
the ONE function anywhere in this app that decides what color a user
is. It's used in several places today — the chart, a small dot next to
each name in Resumen's table, a small dot next to each participant on
the home page's asado cards, the home page's "Resumen del Grupo" cards,
and a bigger version of the same dot on a user's own profile page
header — and any future place a user's identity needs a color should
call it too, never re-derive one.

**Exposed to every template as `user_color()` via a context processor**
(`inject_user_color()`, same "inject once, use everywhere" pattern
`csrf_token()`/`version` already use) — a template calls
`{{ user_color(row.user_id) }}` directly; app.py never needs to
pre-compute a "color" key into a query result just so a template can
read it. This is WHY `index()`'s participants query now selects
`users.id AS user_id` (it didn't before this feature existed) — any
new query whose rows get a color swatch needs to select the user's id
too, or `user_color()` has nothing to key off of in that template.

**The swatch is a small dot (`.user-color-dot`, style.css), not a
filled background or a colored name** — consistent with the dataviz
skill's rule that text never wears the data color, and with two of
this palette's eight colors sitting under this app's own 3:1 contrast
floor (see above): the dot supplements the name, it never becomes the
only way to tell who's who. It's a plain inline `<span>` with an
inline `style="background-color: ..."` (the color is per-row runtime
data, not a fixed class, so a CSS class per color doesn't make sense
here) — this reliably trips the VSCode CSS-in-`style`-attribute
linter into flagging "at-rule or selector expected" on that line,
because the linter tries to parse the Jinja `{{ user_color(...) }}`
expression as literal CSS and chokes on it. Same false-positive
category CLAUDE.md already documents for `_asado_form.html`'s
`{{ weights|tojson }}` inside a `<script>` tag — cosmetic, doesn't
affect the running app, left as-is rather than restructured just to
quiet an editor warning.

**Renaming note**: this constant was called `RESUMEN_CHART_PALETTE`
until this feature existed — if you're looking at an old commit or an
old comment that still says that name, it's the same palette, just
before it was reused beyond the chart alone.

### User profiles — HISTORY: the page before #34 (see "Perfil (#34)")
`/usuario/<user_id>` (`user_profile()` in app.py + `user_profile.html`)
is a person's own page: four stat tiles (Puntos Totales,
Participaciones, Promedio x Participación, Posición), a monthly
asados-attended bar chart, and their full participation history.
Reachable by wrapping a name + color dot in an `<a href="{{ url_for
('user_profile', user_id=...) }}">` — done today in Resumen's table,
the home page's participant lists, and the home page's "Resumen del
Grupo" cards below.

**Same display-name rule as everywhere else**: only `name` is shown,
never `username` — see the "Display name vs. login username" note.
This page is reachable by every logged-in user about every OTHER user
(not admin-gated, same visibility as Resumen or Actividad — there's
nothing here a `login_required` doesn't already cover), so it follows
the same rule as every other non-`/config` view.

**"Posición" is computed the same way twice, independently** — once
here (ranking among users with `SUM(points)`, users with zero
participations omitted) and once inside `build_group_summary()` for
the home page cards. This is a small, deliberate duplication rather
than a shared helper: the two aren't quite the same query (this one
also needs the RANK of one specific user, not just the sorted list),
and two five-line SQL queries were judged not worth a shared
abstraction over. If Resumen's own sort/rank logic and this one start
drifting in what "the standings" means, that's the signal to
consolidate — not before.

**The profile chart is a monthly bar chart (`build_user_monthly_chart_data()`
in app.py), not the cumulative-points step-line it originally shipped
with** — replaced outright in v1.5.0 at the user's request ("a simple
bar chart with sum of asados by month"), not kept as a second chart
alongside it. It COUNTS asados attended per calendar month, not points
scored — the four stat tiles above it already show the points total,
and the group-wide points-over-time story already belongs to Resumen's
ranking replay (`build_ranking()`); this one answers a different
question ("how often have I actually been showing up"), so it
deliberately doesn't re-plot the same number a second way. One flat
bar color (this user's own `get_user_color()`), never a magnitude
color ramp — the dataviz skill's "one series → one color" rule: height
already encodes the count, a color gradient keyed to that same count
would just be a second, redundant encoding of it. Rounded top corners /
square baseline via Plotly's `marker.cornerradius` (added specifically
for this — see the "Resumen's chart" section below, which flagged this
as "not yet used, planned").

**Every month in the range gets a bar, including zero-count months** —
`build_user_monthly_chart_data()` fills gaps in Python after the SQL
`GROUP BY` (which only ever returns rows for months with ≥1 asado); a
quiet stretch is real information ("nothing happened here"), and
silently skipping from e.g. Mar to Jul would visually read as if no
month existed in between rather than "zero, zero, zero, zero". The
range runs from this user's own earliest participation month through
the CURRENT real-world month (`datetime.date.today()`), not their
latest participation — so someone who's gone quiet for a while shows
that gap running right up to the present, instead of the chart quietly
stopping the month they were last around (which would look identical
to "still active, just not updated yet").

**No legend, no rangeslider/rangeselector, no modebar at all**
(`displayModeBar: false`) — this is a small "how's my month been"
glance, not Resumen's multi-user comparison chart; there's nothing
here worth zooming/panning into, and the page title + chart title
already say whose counts these are. `dtick` is computed client-side via
a small integer-step helper (now `integerStep()` in `profile.html`) rather than
left to Plotly's own auto-ticking — the y-axis is always a whole count
of asados, and Plotly's default tick spacing has no idea of that and
will happily offer a fractional gridline like 2.5 for a small max.
`#profile-chart`'s CSS height (320px) was kept as-is from the original
line-chart version — verified by screenshot that a short bar chart
fits the same space comfortably, no re-tuning needed.

### "Resumen del Grupo" — the home page's friendly summary strip
A row of compact, pill-shaped cards at the very top of the home page —
literally the first thing on the page (moved ahead of "Listado de
Asados" itself in v1.5.0, at the user's request) — one per participant:
color dot, name (linked to their profile), total points, and a
participation count. `build_group_summary()` in app.py builds it;
deliberately NOT a second standings table — no per-category weight
breakdown, no sortable columns, none of Resumen's own density. This
answers "who's around and roughly how are they doing," not "exactly
how did they get there" — Resumen (or now, clicking into a profile) is
for that.

**Its title is a real `<h2>` (`.group-summary-title`), not an `<h3>`
with a custom font-size override** — since it now leads the page, it
needed the SAME visual weight as "Listado de Asados" below it, and the
simplest way to guarantee that is literally sharing `h2`'s existing
`font-size: 1.7em` rule rather than hand-picking a new number that
could drift out of sync with it later. Two `<h2>`s on one page is
fine — they're two peer sections, not a hierarchy violation.

**v1.5.0's full home-page order, top to bottom**: success/error
messages, "Resumen del Grupo", "Listado de Asados" with a green "Añadir
Asado" shortcut button on the same row (`.section-header`, since 2.1.0
- it used to take a row of its own), the filter form, then the asado
card list + pagination. The shortcut button (an
`<a class="primary-button primary-button-green">`) duplicates the
navbar's own "Añadir Asado" link on purpose — the same reasoning that
got "Inicio" added to the navbar in the first place: not everyone
reliably notices a navbar link, and the single action most worth
surfacing deserves a second, harder-to-miss entry point right in the
page flow. It reuses `.primary-button-green` (style.css) rather than
plain `.primary-button` specifically so its fill matches the navbar's
own `.nav-link-add` green (`--color-green`/`--color-green-hover`) —
same color, same action, wherever you meet it.

**ALL-TIME and completely independent of the home page's own filters**
(`?date_from=`/`?year=`/`?month=`/`?user_id=`) — same reasoning as
Resumen's chart being independent of its own Año/Semestre filters: a
summary that reshuffled or changed size every time someone narrowed
the asado list below it would be a worse "who's in this group"
snapshot, not a better one. Its people come from `standings.totals()`
(#14): the same rounded totals and the same order as Resumen's ranking,
so the two "who's ahead" views never disagree with each other.

**The subtitle line ("X personas participando en Y asados desde
YYYY") is the one place in this app that reformats a date for
friendliness** — everywhere else (asado cards, Base de Asados) shows
the raw `YYYY-MM-DD` on purpose, for precision. This is a summary
blurb, not a data field, so trimming `earliest_date` down to just its
year (`[:4]` in the template) reads more like a sentence a person
would say and less like a database dump — a deliberate exception to
the "show dates raw" convention, not an oversight.

### Recurring locations — a quick-fill pool, deliberately NOT linked to asados
`locations` (schema.sql) holds a small, user-curated pool of named
places ("Casa de Nico", "Quincho El Bosque") — managed at `/ubicaciones`
and exposed on the asado form (`_asado_form.html`) as an "Ubicación
guardada" `<select>` above the existing address/map picker.

**`name`/`address`/`latitude`/`longitude` are all NOT NULL on this
table** — unlike `asados.location` (which stays free/optional, see its
own comment in schema.sql), a location saved to the reusable pool is
useless as a future quick-fill without a real address AND coordinates.
Enforced three ways at once, deliberately redundant: (1) the HTML
`required` attribute, (2) friendly `?error=` checks at the top of
`create_location()`/`edit_location()` in `app.py`, (3) `NOT NULL` in
`schema.sql` as the last-resort DB-level backstop — same "form-required
= DB NOT NULL" pattern `asados.nombre`/`coccion`/etc. already use.
`maybe_save_location()` (called from the asado form's "Guardar esta
ubicación" checkbox) mirrors the same check but SILENTLY no-ops instead
of erroring if address/lat/lon are missing — very possible there, since
the asado form's own location can be freely typed without ever being
geocoded (no suggestion/map point picked); the asado itself must still
save fine either way, it just won't be added to the pool.

**`_location_picker.html` is the ONE place the address-autocomplete +
Leaflet map-modal component exists** — extracted out of
`_asado_form.html` specifically so `/ubicaciones`' own "Nueva Ubicación"
form could reuse the exact same picker (same reasoning CLAUDE.md
already gives for why `_asado_form.html` itself is a shared partial:
two hand-copied map pickers would eventually drift). It takes
`location_value`/`latitude_value`/`longitude_value` (prefill),
`location_field_name` (which `name=` the address input submits under —
`"location"` for the asado form, `"address"` for `/ubicaciones`, since
that's each route's own column name), and `location_required` (adds
HTML `required` on the address input, AND blocks that `<form>`'s submit
via JS until latitude/longitude actually have values — `/ubicaciones`
sets this, the asado form doesn't, since its own location stays
optional). **Only ever include this partial ONCE per page** — its
`<script>` declares top-level `const`s and fixed element ids
(`#location`, `#map-modal`, ...) that would collide if included twice.
This is exactly why, on `/ubicaciones`, only the "Nueva Ubicación" form
got the full picker — each EXISTING saved location's own inline edit
row deliberately kept plain required text/number fields instead of a
second picker instance (a real product/scope decision, not a
last-minute cut corner: making N simultaneous map-picker instances
safe on one page needs a per-instance id-prefix refactor this
component doesn't have yet — revisit if that's ever actually wanted).

**Coordinates are shown, but never directly editable, on the picker
itself.** `_location_picker.html` renders a read-only "📍 Coordenadas:
lat, lon" line under the address field (`#coordinates-display`),
kept in sync by `updateCoordinatesDisplay()` — called from
`selectAddress()` (covers both the autocomplete-click and map-click
paths) and, cross-`<script>`-tag, from `_asado_form.html`'s "Ubicación
guardada" dropdown handler too (same "top-level `const`/function
declared in one `<script>` tag stays visible to a later one on the
same page" mechanism the shared `locationInput`/`latInput`/`lonInput`
already rely on). It's deliberately NOT an editable field: latitude/
longitude only ever come from picking a real suggestion or map point,
never free-typed, so there'd be nothing meaningful to type into a
coordinates input directly — this is purely a "here's what got
captured" confirmation.

**"Ubicaciones Existentes" is a compact spreadsheet-style TABLE**
(`ubicaciones.html`, reusing the same `.spreadsheet-table`/
`.spreadsheet-wrapper` classes Base de Asados already uses), not one
big stacked card per location — one row per saved place, editable
cells, a 💾 button per row applies just that row's changes. Each row's
`<form>` is declared SEPARATELY, right before the table (not nested
inside `<table>`/`<tbody>` — a `<form>` isn't valid table-model
content there; browsers silently hoist it out and break the layout),
and every cell's input/button is tied to its row's form via the
standard HTML5 `form="location-form-<id>"` attribute rather than DOM
nesting. The delete button reuses the same `formaction` trick as
before (same form, different target URL for that one button).

**Compacted horizontally on request** (it was noticeably wide with 4
separately-boxed fields per row): Latitud/Longitud share ONE
"Coordenadas" `<th>`/`<td>` — still two independently-submitted
`name="latitude"`/`name="longitude"` inputs, just laid out side by
side (`.loc-coord-pair`) instead of two full columns each with their
own header/border/padding overhead. "Agregada por" isn't its own
column at all anymore — it's a `title` tooltip on the Nombre cell,
since it's nice-to-know info, not something worth a whole column's
width. Purpose-specific width classes (`.loc-name-input`,
`.loc-address-input`, `.loc-coord-input`) replace one generic
`input[type=text]`/`input[type=number]` rule, since Nombre/Dirección
need real room to read a value and a coordinate never does. The
browser's default up/down spinner arrows on Latitud/Longitud are
removed too (`.spreadsheet-table input[type="number"]` in style.css) —
they don't add anything on a coordinate field (nobody increments a
latitude by 1 with a click); this is scoped to `.spreadsheet-table`
only, not applied globally, since spinners ARE genuinely useful on
fields like "Cantidad de personas" elsewhere.

**Picking a saved location is a one-time PREFILL, not a live link.**
Choosing one just copies its `address`/`latitude`/`longitude` into the
SAME `location`/`latitude`/`longitude` fields the free-typed/map-picked
flow already fills (see the dropdown's `onchange` handler in
`_asado_form.html`) — `asados` has no `location_id` foreign key to
`locations` at all, on purpose. This means later renaming or deleting a
saved location on `/ubicaciones` can NEVER retroactively change any
asado that already used it; each asado's `location` text is a plain,
independent snapshot from the moment it was saved — same "frozen at
the moment of use" philosophy as weights/points elsewhere in this app,
just applied to convenience data instead of scoring data. If you ever
need to know which saved location (if any) a past asado's address
corresponds to, that's a manual/fuzzy lookup by text, not a join —
there's no stored relationship to query.

**Using a one-off, never-saved location (the app's original behavior,
before this feature existed) still works exactly as before, with zero
extra clicks.** The "💾 Guardar esta ubicación para reutilizarla más
adelante" checkbox next to the location fields defaults UNCHECKED —
only ticking it (and giving it a short name in the field that then
reveals itself) adds the just-used address/pin to the pool via
`maybe_save_location()` (asado_record.py), called by
`asado_record.create()`/`update()` right before their `db.commit()`. Leaving it
unchecked is a complete no-op as far as `locations` is concerned.

**Duplicate names are silently skipped, not an error.** If the
submitted `location_name` (case-insensitive) already matches an
existing saved location, `maybe_save_location()` just returns without
inserting — the asado itself still saves normally either way. Fixing
or renaming an already-saved location is what the `/ubicaciones` page's
own edit form is for, not something a same-named checkbox submission
should silently overwrite.

**Permissions mirror the exact asado create/edit/delete asymmetry**:
any logged-in user can add a new saved location or edit an existing
one's name/address/coordinates (`create_location`/`edit_location`, both
`@login_required`); only an admin can remove one from the pool
(`delete_location`, `@admin_required`) — same reasoning as
`delete_asado`: removing a shared resource other people may be relying
on is the one genuinely destructive action here, editing/adding isn't.

**`created_by` is a real FOREIGN KEY with `ON DELETE SET NULL`, not a
frozen name column** — unlike `activity_log`'s `actor_name`, this isn't
an audit trail (nobody needs to prove who added a location after the
fact the way they'd need to prove who edited an asado), so a live
`LEFT JOIN` to `users.name` for display is enough; if that user account
is later deleted, the "Agregada por ..." line just stops showing a
name instead of needing its own frozen copy.

### CSRF protection
Every POST route (`login`, `/config/profile`, `/config/users/create`,
`/config/users/<id>/delete`, `/asado/new`, `/asado/<id>/edit`,
`/asado/<id>/delete`) is protected by a
hand-rolled token check in `app.py`, not a library like Flask-WTF —
kept dependency-free like the rest of the project (`requirements.txt`
is just `Flask`). The mechanism: `ensure_csrf_token()` (a
`before_request` hook) puts one random token in `session["csrf_token"]`
the first time a browser shows up; `csrf_token()` is injected into
every template via `@app.context_processor` so forms can embed it as
`<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">`;
`validate_csrf_token()` (another `before_request` hook, checked on
every POST regardless of route) rejects the request with 400 if the
submitted token doesn't match the session's. **Any new POST form must
include that hidden input, or it will always 400.**

### Double-submit protection — why /asado/new alone needs it
**A user added one asado and got two, one second apart.** The cause was
a double-tap on a phone: nothing in the form stopped a second
submission, and the timestamps in `/actividad` proved it was two
separate POSTs rather than anything server-side (the asado `INSERT` is
a single statement with no loop, so one request can only ever create
one asado).

**`/asado/new` is the ONLY POST route in this app that needed fixing,
and that's worth knowing before "hardening" the others.** Every other
one already has a natural backstop: a duplicate username hits a
`UNIQUE` column, a duplicate location name hits an explicit check,
`edit_asado()` replaces wholesale so running it twice is idempotent,
and a second delete no-ops. Creating an asado had nothing — no
uniqueness constraint exists or should (the group really does hold two
asados on the same day).

**Two layers, the same shape as every other validated thing here.**
`_asado_form.html` disables its submit button on the way out, which
stops the tap from becoming a request at all; `issue_form_token()` /
`consume_form_token()` in app.py mint a ONE-SHOT token per rendered
form, so a replayed POST is refused even with JavaScript off.

**The client guard is registered LAST on purpose, and checks
`event.defaultPrevented` first.** Two earlier submit handlers can
cancel a submission — the duplicate-participant check, and
`_location_picker.html`'s "pick a real point first" check. Disabling
the button on a submission that got cancelled would leave the form
**permanently unsubmittable**: the user couldn't fix the very error
they were just told about without reloading and retyping everything.
There is a browser test for exactly that path. Nothing is needed for
empty required fields — the browser blocks those before a submit
event fires at all.

**The token is NOT the CSRF token and doesn't replace it.** CSRF asks
"did this come from our site?" and deliberately reuses one per-session
value, which says nothing about whether a submission was already
processed. This asks "have I already acted on this exact form?".

**What it does and does not cover** — measured, not assumed. The token
is minted per RENDER, so the same rendered form submitted twice (a
double-tap, a back-button return to a *cached* page, a replayed POST)
presents a spent token and is refused. A form the browser genuinely
RE-FETCHED carries a fresh valid token and is accepted, because from
the server that is indistinguishable from someone deliberately
entering a second asado with the same details. There is deliberately
**no content-based check** ("same name and date within N seconds"):
silently refusing a legitimate save would be a worse failure than a
rare duplicate that takes two clicks to delete.

**`session["form_tokens"]` is a LIST, not one value**, capped at
`FORM_TOKEN_HISTORY` (8). Someone can legitimately have two asado
forms open — two tabs, or a back-button revisit — and a single-slot
token would make whichever they submitted second look like a
duplicate. There's a test for the two-tab case.

### CSV export sanitizes formula-injection payloads
`sanitize_csv_cell()` in `app.py` prefixes any exported string starting
with `=`, `+`, `-`, or `@` with a `'`, so a value like `=HYPERLINK(...)`
placed in an asado's `nombre`/`location` or a user's own `name` (both
editable by any logged-in user) can't turn into a live formula when
someone opens `base_asados.csv` in Excel/Sheets. Applied generically by
type (only `str` values are touched — numeric columns pass through
untouched), so new columns added to `BASE_ASADOS_QUERY` are covered
automatically as long as they're written out via the same
`sanitize_csv_cell(value) for value in (...)` pattern used by
`build_base_asados_csv_response()` (see the next section — both CSV
routes share that one function).

### Looker Studio / Google Sheets export — a token-gated CSV, not a DB connector
Looker Studio (formerly Google Data Studio) has no SQLite connector at
all — it only talks to things like Google Sheets, BigQuery, or a
handful of specific databases. Rather than migrate the app off SQLite
(a hosting/architecture change, not a reporting one — and disproportionate
for a friend-group hobby app), the bridge is: `/export/base-asados.csv`
serves the same data as the existing "Exportar CSV" button, a Google
Sheet cell runs `=IMPORTDATA("https://.../export/base-asados.csv?token=...")`
against it (Sheets refreshes that on its own every couple of hours, and
instantly on demand), and Looker Studio connects to that Sheet with its
ordinary, built-in Sheets connector. The only new code is the one route
— no Google Cloud project, no service account, no OAuth setup, keeping
the project's "one dependency in `requirements.txt`" ethos intact.

**Both CSV routes share one function, `build_base_asados_csv_response()`**
— the header row, sanitization, BOM prefix, everything. This is the
same "one place decides the shape" pattern as `BASE_ASADOS_QUERY` and
`config.py`'s `FORMULA`: two independent copies of a 21-column list
would eventually drift, and the 1.0.0 audit already found exactly that
failure mode once (see "Base de Asados showed two columns under the
wrong headers" below) — a second copy is a second chance to make the
same mistake.

**Why a TOKEN instead of the normal login** — this is the one
deliberate exception to "every route is protected," and it's
deliberate for a real reason: Google Sheets' `IMPORTDATA()` can't fill
in a username/password or carry a session cookie, it just fetches a
URL. A long random secret in the query string is the standard way to
let a non-interactive fetcher in without a real login system — the
same pattern most no-code integrations (Zapier, Make, etc.) use.

**Why `secrets.compare_digest()` here specifically, when the CSRF
check elsewhere in this file just uses `!=`.** `EXPORT_TOKEN` is a
single, long-lived secret guarding real personal data (names,
addresses, points) over a path with literally no login at all — a
meaningfully higher bar than the CSRF token, which is per-session,
short-lived, and only ever compared against requests that already
carry a valid login cookie. `compare_digest()` takes the same amount
of time regardless of how much of the token matches; a plain `!=`
leaks a few nanoseconds of extra time per correct leading character,
in principle enough to brute-force the token one character at a time
given enough requests. Not needed for the CSRF token (too short-lived,
too low-value a target to be worth the attack); worth it here.

**Since v2.0 there is one token PER GROUP**, in
`asado_groups.export_token` (accounts.db), and the token is also what
decides WHOSE data the CSV contains — there's no login to say which
group is asking. `find_group_by_export_token()` compares against every
group's token with `compare_digest()` (and keeps looping after a match,
so timing reveals nothing about which group matched); the route then
calls `use_group()`. One token per group means a leaked Sheets link
exposes one group, never all. `migrations/archive/to_groups.py` copied the old
`export_token.txt` value into "Parrilla y Alma", so the existing Sheets
formula kept working; that file (still gitignored) is no longer read.
**Rotating a group's token** is an UPDATE of that row (there's no
command for it yet — add one to `manage.py` (`brasa/commands/groups.py`) the first time it's
needed); the old URL in the Sheet stops working immediately. Do this
if a token ever leaks (shared in a screenshot, a chat log, etc.).

**Setting it up**: get the group's live token with `python3
manage.py groups` in a PythonAnywhere Bash console (or locally) —
tokens are LOCAL to each environment's accounts.db, so dev and live
differ on purpose. Then in a Google Sheet:
`=IMPORTDATA("https://asados.pythonanywhere.com/export/base-asados.csv?token=PASTE_HERE")`.
Point Looker Studio's Google Sheets connector at that sheet. Never
paste the token itself into the Sheet's visible cells if the Sheet
might ever be shared — put the formula in a cell on a hidden/protected
tab if that's a concern.

### The points formula is literal, evaluable text — not code
`config.py`'s `FORMULA` variable (e.g.
`"(0.6 * carne + 0.4 * coccion) * superficie * local * rol"`) IS the
formula, evaluated at runtime with Python's `eval()` inside
`calculate_points()`. This was a deliberate end-point after several
earlier iterations that each had a "formula lives in two places" bug
risk (Python for real calculation, hand-written JS for the live
preview — they drifted out of sync at least once in practice).

**Since Dec 2026 the WEIGHTS are changed in the backoffice, not here
(see "The backoffice"); if the FORMULA ever needs to change, `config.py`
is the ONLY file that should need editing.** The browser's live preview
(in `new_asado.html`) asks the server for real numbers via
`/api/points`, and builds its on-screen equation text by substituting
`VARIABLE_LABELS` (also in `config.py`) into the same `FORMULA` string
— so the display can never show a different shape than what's actually
calculated. Do not reintroduce a second, hand-written copy of the
formula's math or shape in JavaScript.

`eval()` is safe here specifically because `FORMULA` only ever comes
from this source file (edited by the developer), never from user
input submitted through a web form.

### Brasa (3.0.0) — the live look, and what was decided applying it
Issue #23 moved the whole app to `docs/brand/BRAND.md` in one change, as
ADR 0002 asked (no page-by-page restyling). Decided with the user in a
design session; the rule of thumb throughout was "BRAND.md wins". The
two sections after this one ("Visual design" and "UI refresh (2.1.0)")
are the HISTORY of the dark theme it replaced - their reasoning about
type tokens, radii, icons and link underlines still holds, their
colours and fonts don't.

- **Light only, for now.** Pergamino page, Papel cards, Nogal text,
  Burdeo for titles, links, primary buttons and what's active, Verde
  Potrero only for "Añadir Asado" and success. No dark mode (the user's
  call: "light only for now"); `color-scheme: light` in `:root`.
- **Two layers in `:root`**: `--brasa-*` are BRAND.md's colours
  verbatim (the smoke test compares them to BRAND.md's table), and the
  `--color-*` ROLES point at them. Rules only ever use roles. New roles
  in 3.0.0: `--color-border-strong` (Ceniza oscura: inputs and buttons,
  because Gris Ceniza is 1.3:1 on cream - fine for a divider, invisible
  as the edge of a field), `--color-on-accent` (Pergamino text on
  burgundy/green fills, replacing `white`), `--color-highlight-on-accent`
  (Cuero, only ever drawn on burgundy). `--color-gold` is gone.
- **No hex colours outside `:root`** - the smoke test enforces it.
  Message icons are a CSS mask, so their data-URI SVG carries no colour.
- **No gold, no red.** The navbar's brass rail was removed; the
  current-page underline and text are Cuero; the footer rule is
  Ceniza. Errors are Burdeo on Burdeo claro and ALWAYS carry an icon
  (a CSS `::before` on `.error-message`/`.success-message`, drawn once
  rather than in ten templates), because burgundy also means "link".
- **The header is the B + the group's name, NOT B + "BRASA".** The plan
  said B + BRASA logotype, but BRAND.md forbids building a horizontal
  version of the logo, and two logo files side by side is one. Its own
  header pattern is "isotipo + group name or page title". So the app
  name lives on the login page (the full stacked logo), in the tab
  title ("Resumen – Brasa"), the favicon and the footer ("Brasa ·
  vX"), which no longer repeats the group name.
- **Logos are `<img>`s of the masters**, from `static/brand/` (copies of
  `docs/brand/logo/`, byte-identical, smoke-tested). `_brand.html`'s
  `brand_mark()` is now the Cuero isotipo; `static/favicon.svg` is the
  Pergamino isotipo path, unchanged, translated onto a Burdeo square at
  50% height (BRAND.md's app-icon rule) - regenerate it from the master
  if the logo changes.
- **Fonts**: Besley 700/800/900 for titles and numbers, Libre Franklin
  400/600/700 + a real 400 italic (the login quote) for everything
  else, as `--font-title`/`--font-ui`. Besley's default digits are
  old-style (a short "0"), so titles and stat numbers set
  `font-variant-numeric: lining-nums`. Plotly reads `--font-ui` too.
- **Type scale = BRAND.md's** (12/13/16/18/28 + a new `--text-3xl` 40px
  for stat numbers in Besley Black). 24px (`--text-xl`) stays for the
  meat icons. The user compared it against the 2.1.0 sizes on the same
  Brasa pages before keeping it.
- **Per-user colours were replaced** (see "Resumen's chart"); the
  (since removed) Resumen chart's ACTIVE period button is Burdeo claro, not burgundy:
  Plotly gives those buttons one text colour for every state, and Nogal
  on Burdeo is 1.4:1. Its toolbar is transparent with the page's colours.
- **The navbar breakpoint was 1260px** (re-measured; 1202px since Dec 2026; see the navbar
  notes for the 15ch group-name cap and why).
- **Out of scope, on purpose, each its own issue**: the bottom menu
  (#24), podium medals/leader section (#25), selectable icon circles on
  the asado form (#26). Renaming the URL/repo was also left out.

### Visual design (HISTORY, the dark theme until 2.2.1): "old money Texas classic", informed by a real book
Until 3.0.0, `static/style.css` targeted a specific look — walnut-wood browns and
leather tones for backgrounds/surfaces, a burgundy/scarlet red as the
accent, a muted brass/gold used sparingly for trim. This wasn't
invented from a mood board: it was revised after actually studying
*The Designer's Dictionary of Color* (Sean Adams) — a PDF with no
text layer (image-only pages), opened by rendering pages to PNG with
PyMuPDF and reading them directly. It was never committed and is no
longer on disk; its note is `docs/research/designers-dictionary-of-color.md`. Specific pages
that drove decisions, if this direction ever needs revisiting:
- **Brown chapter** (p.209): "a palette of shades of brown... can read
  as sophisticated and solid" — validated the wood-brown backgrounds.
- **Scarlet chapter** (p.93): other names include Burgundy and Brick;
  cultural meanings cite Catholic cardinals' robes and the benches of
  the British House of Lords — i.e. prestige and power, not fire. This
  is why the accent is a burgundy/scarlet, not the brighter orange-red
  it started as.
- **Metallic chapter** (p.245): "gold... can add elegance and
  richness," but the book also warns overuse cheapens it — this is why
  `--color-gold` is kept to the navbar (its bottom-border "brass
  rail" and the current-page underline) and one short rule above the
  footer, never scattered around as a general accent.
- **The book's own heading AND body text** (photographed and zoomed
  into directly) turned out to be a single classic, moderate-contrast
  serif in the Garamond/Caslon tradition — not the softer, quirkier
  'Fraunces' this app used before. That's why headings now use 'EB
  Garamond', the closest Google Fonts match.
- The book's own section labels ("CULTURAL MEANINGS", "SUCCESSFUL
  APPLICATIONS") are small, uppercase, and letter-spaced rather than
  plain bold text — copied into this app's table headers and tiny meta
  labels (`text-transform: uppercase; letter-spacing: ...`). Form and
  filter labels used it too until 2.1.0, which moved them to sentence
  case: in caps everywhere it read as a generic template tell rather
  than as a choice.

CSS custom properties are still defined once at `:root` (`--color-bg`,
`--color-surface`, `--color-accent`, etc.) — change the palette by
editing those variables, not by hunting down individual hex codes.
Headings (and prose-like text) use 'EB Garamond'; compact UI chrome
(buttons, table cells, form inputs) stays on 'Inter' for small-size
legibility — both loaded from Google Fonts in `base.html` (same CDN
pattern as Leaflet), with system-font fallbacks if that CDN is
unreachable.

### UI refresh (2.1.0) — one visual system (structure still current; colours/fonts superseded by Brasa)
From a full look-and-feel review, every item approved by the user (and
previewed on a branch first). The palette and both fonts were kept on
purpose; what changed is CONSISTENCY:

- **Type scale: six sizes** (`--text-xs` … `--text-2xl`, 12/14/16/19/
  24/28px, in rem). There were twenty, many 0.85–0.95em apart and
  compounding when nested. **Every font-size uses a token — don't add
  a raw size.**
- **Three radii** (`--radius-s` 6px controls, `--radius-m` 10px
  panels, `--radius-pill` chips/tags), and **no drop shadows** (nearly
  invisible on a dark background; the wood border frames things).
- **Colour roles: coral means CLICKABLE, only.** Points, weight hints
  and the sorted Resumen header went back to cream/tan; burgundy fills
  only primary buttons. Before using `--color-accent-text`, ask
  "can you click this?".
- **Link underline rule:** standalone links (names, titles, buttons)
  never underlined at rest, underlined on hover; **links inside a
  sentence (`p a:not([class])`) keep a soft underline** — colour alone
  failed the 3:1 link-vs-text contrast axe-core checks.
- **Icons: `templates/_icons.html`, Lucide line icons** (ISC, pinned
  v0.460.0, copied as plain SVG — no library). `{% from "_icons.html"
  import icon %}` then `{{ icon("calendar") }}`; pass `label=` only for
  an icon standing alone. They replaced 18 different UI emoji. Each
  icon is written as a literal branch in the macro, **not printed with
  `|safe`** — "no `|safe` anywhere" stays true. Imports aren't passed
  down from base.html: every template (and partial) that uses
  `icon()` imports it itself.
- **Brand mark: `templates/_brand.html` + `static/favicon.svg`**, the
  same hand-drawn two-tone flame (change both together). Replaced the
  🔥 emoji logo; also the browser-tab icon.
- **Quiet navbar** (text links + icons, brass underline for the
  current page, green "Añadir Asado" the only filled item, an account
  group at the end) — breakpoint re-measured to 1240px (1260px since Brasa), see above.
- **Per-page tab titles** via `{% block title %}` (base.html renders
  "<page> – Asados").
- **Layout:** the login page is a centred card with the brand and the
  Indio quote as epigraph (the footer hides its own copy there);
  home cards show title+date, icon+text details and participants as
  aligned name/rol/points columns; Actividad is one panel with a
  divided timeline; form buttons size to their label on desktop and go
  full width on phones; "+ Añadir otro…" are light dashed buttons.
- **The CSS lives in a marked "UI REFRESH (2.1.0)" section** in
  style.css, placed before the touch/phone section (which must keep
  the last word). It deliberately never sets `display` on
  `.navbar-right` — that would beat the phone menu's media query (the
  source-order bug recorded in the navbar notes).

**Two different reds, on purpose** (dark theme only - on Brasa's cream page both roles point at Burdeo, see "Brasa (3.0.0)"): `--color-accent` (deep burgundy)
is for FILLS — navbar, primary/secondary button backgrounds — where
white/cream text sits on top of it, so the fill itself can be dark.
`--color-accent-text` (a brighter brick-red, closer to the book's
actual Scarlet swatch) is for TEXT ON a wood-toned surface — links,
card titles, `.weight-hint` — because the darker burgundy is nearly
illegible as text against the similarly dark `--color-surface`/
`--color-bg`. If you add a new red usage, pick whichever variable
matches which side of that contrast pair you're on; don't just reach
for `--color-accent` by habit.

Buttons and button-like links (including `<a>` tags styled as
buttons!) are filled, never bare outlines, and never keep the
browser's default underline — `.secondary-button`/`.primary-button`
both set `text-decoration: none` explicitly for exactly this reason
(an `<a class="secondary-button">` like "Exportar CSV" or "Cancelar"
kept an underline for a while before this was caught — the class
alone doesn't remove link styling, you have to say so). A fully
transparent button also read as unfinished/broken against the textured
wood background, especially ones not sitting directly next to a filled
`.primary-button` for contrast — keep new secondary actions filled the
same way, with an explicit `text-decoration: none` if it's ever an `<a>`.

`h1`–`h4`/`p`/`ul`/`ol` all get small explicit margins near the top of
`style.css`, instead of relying on the browser's default UA-stylesheet
margins (~1em top+bottom on every heading/paragraph) — that default
was the actual cause of the home page's asado cards once looking too
spaced out around the title/meta/description/"Participantes:". If a
new component still looks loosely spaced, check whether it's an
unstyled native element (a plain `<p>`/`<hr>`/`<button>` with no class)
before adding margin overrides — `hr` and the bare `button` element
both needed their own explicit dark-theme styling for the same reason
(their browser defaults are designed for a light background and
render badly, or invisibly, on a dark one). Similarly, `a` has an
explicit global color — without it, any link missing a more specific
class (like a couple were, before this pass) falls back to the
browser's default blue and clashes with the whole palette.

**Gotcha that caused real, live spacing bugs**: `.asado-card h2`
existed in the CSS for a while but `index.html`'s card markup actually
uses `<h3>` — the selector silently matched nothing, so that margin
override never applied. If a CSS rule targeting a specific tag/class
seems to have no effect, verify the selector actually matches the
current template markup before assuming the value itself needs
tweaking.

### Maps: OpenStreetMap + Leaflet, not Google Maps
Chosen specifically to avoid requiring a Google Cloud billing account
for a hobby project. Address autocomplete and reverse geocoding use
Nominatim's free public API (debounced client-side to be respectful of
rate limits), both called directly from the browser in
`new_asado.html`. Don't swap this for Google Maps without discussing it
— it changes the setup burden for the user significantly.

### Home page date filter: Flatpickr, not two plain date inputs
`index.html`'s "Fecha" filter is a single calendar with a highlighted
range (click a start day, click an end day — like an airline booking
site), via Flatpickr loaded from CDN (same per-page-scoped pattern as
Leaflet). `monthSelectorType: "static"` is set deliberately — Flatpickr's
default month picker is a native `<select>`, and that dropdown's OPEN
popup is drawn by the OS in a context that doesn't reliably pick up our
dark theme (rendered white-on-white regardless of CSS given to its
`<option>`s, and native select popups can't even be screenshotted for
testing — Playwright can't capture them, they're outside the page's
rendered layer). `"static"` shows the month as plain text navigated by
the `<` `>` arrows only (same as the year already works via a plain
number input), sidestepping the whole problem instead of fighting it.
Several other real gotchas were hit building this, worth knowing before
touching it again:

- **Theme overrides must live in `index.html`, not `static/style.css`.**
  `style.css` loads in `<head>`, before Flatpickr's own CDN stylesheet
  (which loads inside `{% block content %}`, later in the document) —
  at equal CSS specificity, whichever rule appears LATER in the
  document wins, so an override in `style.css` would silently lose to
  Flatpickr's own default (light) theme. The fix was to put the
  override `<style>` block directly in `index.html`, right after
  Flatpickr's `<link>`, guaranteeing it loads after.
- **The range-highlight colors need `!important`.** Flatpickr's own
  CSS bundles `.selected`/`.startRange`/`.endRange`/`.inRange` (plus
  `:hover`/`:focus`/edge-of-month variants) into one long
  equal-specificity rule per state. Even loaded after it, a plain
  override kept losing to it in testing — `!important` is the correct,
  standard tool here (overriding a vendored library's bundled theme),
  not a hack.
- **`dateFormat` is BOTH the display format AND what Flatpickr uses to
  *parse* `defaultDate`.** Setting `dateFormat: "d/m/Y"` for a nicer
  display, while also feeding it ISO `"YYYY-MM-DD"` strings (from the
  hidden inputs, to prefill the picker when a filter is already
  active) made Flatpickr misparse its own prefill values into garbage
  dates. The fix: keep `dateFormat: "Y-m-d"` (ISO, matching what's
  actually read/written to the hidden `date_from`/`date_to` inputs),
  and use `altInput: true` + `altFormat: "d/m/Y"` for the pretty
  display instead — Flatpickr's own documented mechanism for exactly
  this "internal format ≠ display format" split.
- One side effect of `altInput`: Flatpickr turns the original
  `#filter_date_range` into `type="hidden"` and creates a NEW element
  for what's actually visible/clickable, which the `<label for=...>`
  no longer points at. Fixed by renaming the new element's id and
  repointing the label's `for` attribute right after initialization —
  without this, clicking the "Fecha" label text wouldn't open the
  calendar the way every other filter field's label opens its own input.

### Maps: OpenStreetMap + Leaflet, not Google Maps
Chosen specifically to avoid requiring a Google Cloud billing account
for a hobby project. Address autocomplete and reverse geocoding use
Nominatim's free public API (debounced client-side to be respectful of
rate limits), both called directly from the browser in
`new_asado.html`. Don't swap this for Google Maps without discussing it
— it changes the setup burden for the user significantly.

### Login: session-based, accounts created manually, no public sign-up
- No OAuth yet — Flask's built-in `session` (signed cookie) only.
- There is **no public registration page by design**. A group's first
  admin is created with the group (`manage.py create-group`); that
  admin then creates the rest of the group's accounts from `/config` in
  the browser, or `manage.py create-user <group-slug> ...` from the terminal.
  Don't add a `/register` route without checking first. Logins live in
  accounts.db, not in the group files — see "Groups" above.
- `users.role` is either `"admin"` or `"normal"` (see the `CHECK`
  constraint in `schema.sql`) — PER GROUP, since it lives in the
  group's own file. Only admins can create/delete accounts, and only in
  their own group; normal users can only edit their own name/password.
- **`?next=` after login only ever goes to a path on this site**
  (`is_safe_next_url()`). Before v2.0 any value was followed, an open
  redirect: a crafted `/login?next=https://...` link logged the victim
  in for real, then bounced them to a look-alike page. Note `"//host"`
  and `"/\host"` are both other sites to a browser — the function's
  docstring lists every case it guards.
- Participants in an asado **must be existing registered users**,
  selected from a dropdown (`participant_user_id`) — this was a
  deliberate choice (not the original Phase 1 design, which allowed
  free-typed guest names) made in anticipation of Phase 3's "edit your
  own entries" feature needing real accounts to check ownership
  against.
- `secret_key.txt` is auto-generated on first run and is
  gitignored — it must never be committed (it signs session cookies;
  committing it would let anyone forge login sessions).

## The v1.0.0 audit — what it found, and what to re-check

A full pass over the code, schema, templates and docs before cutting
1.0. Recorded here because the *categories* of bug it found are the
ones most likely to come back:

- **An unauthenticated route hiding in plain sight.** `/api/points`
  had no `@login_required` while all 19 other routes did. It reads and
  writes nothing, so nothing leaked — but "every route is protected"
  had quietly stopped being true. **When you add a route, the decorator
  is part of adding it.** A quick way to re-check the whole set: list
  every `@app.route` and confirm each has `login_required` or
  `admin_required` — as of 1.1.0 there are exactly THREE legitimate
  exceptions: `/login`, `/logout`, and `/export/base-asados.csv` (which
  is gated by its own token check instead — see that route's own
  section — not left open by accident). Any other undecorated route is
  a bug, not a fourth exception.
- **HTML tables tie cells to headers by ORDER, nothing else.** Base de
  Asados had "Cantidad Carne (kg)" showing the Rol weight and "Peso
  Rol" showing kilos of meat, because its `<th>` list got reordered
  without the `<td>` list moving with it. Nothing errors — the data is
  just silently mislabeled. **If you reorder that table, re-verify the
  two lists position by position.** Note the CSV export keeps a
  separate column list on purpose (see the Base de Asados notes above),
  so it was unaffected — but that also means it needs checking
  independently.
- **Foreign keys are not indexed automatically.** SQLite indexes
  PRIMARY KEY and UNIQUE columns only; every `WHERE asado_id = ?` was a
  full scan. Four indexes now exist at the bottom of `schema.sql`. Any
  new foreign key should get one too.
- **Docs rot faster than code.** README still called the app "Phase 3"
  and listed leaderboards and deployment as unbuilt, months after both
  shipped. It's rewritten; keep it in sync when a feature lands.
- **This repo is PUBLIC and the data is personal.** `Base Histórica.csv`
  (real home addresses + GPS coordinates for the whole group) was
  sitting untracked but un-ignored, one `git add .` away from being
  published. It's in `.gitignore` now, alongside `asados.db` for the
  same reason. **Before any `git add .`, check `git status` for data
  files** — the group's addresses are not yours to publish.
  **This one recurred immediately**: the corrected `Base Histórica
  v2.csv` arrived a few days later and was again untracked-but-
  un-ignored, because the original rule named one exact filename. The
  rule is now the glob `Base Histórica*.csv`, which covers a v3 too.
  Prefer a pattern over a literal filename whenever the file is one of
  a series — an ignore rule that only matches the version you happened
  to have in front of you will quietly stop protecting you.

Verified clean, and worth NOT re-litigating: no SQL injection (the
three f-string queries interpolate only hard-coded fragments and a
whitelisted sort column — all user values go through `?` placeholders);
no XSS through templates (Jinja autoescaping is on everywhere, no
`|safe` anywhere) — **but autoescaping only covers what the SERVER
renders**: 2.1.0 found a stored XSS in JavaScript, where
`_asado_form.html`'s points preview glued a participant's display name
(free text, editable by every member) into `innerHTML`. Any user text
handled in JS must go through `textContent`/DOM nodes, never
`innerHTML`; `smoke_test.py --browser` now plants a markup-laden
display name and checks no page runs it; CSRF covers every POST; admin-only routes reject normal
users; the CSV formula-injection sanitizer works; and points written by
the app match `config.py`'s formula exactly.

## Gotchas already hit once (avoid repeating)

- **`static/style.css` is cache-busted via `?v={{ version }}` on its
  `<link>` in `base.html` — don't remove that query string.** 1.2.0
  shipped a real CSS change (the per-user color dots) that was
  genuinely deployed correctly (verified: the live file had the new
  CSS) but was INVISIBLE to anyone who'd already visited the site
  before the update, because their browser was still serving its own
  cached copy of the old `style.css` — no server-side bug at all, a
  client-side caching gap. Appending the app's own `VERSION` to the
  URL means every release naturally busts old caches, since bumping
  `VERSION` is already a required step for every release (see the
  `VERSION` gotcha below). If a future CSS change "isn't showing up"
  for a user after a confirmed-successful deploy, ask them to hard
  refresh (Ctrl/Cmd+Shift+R) before assuming anything else is wrong —
  and confirm the live server's own file is actually correct first
  (`curl` the static URL directly) before spending time on any other
  theory.
- **`.gitignore` leading whitespace**: a previous edit accidentally had
  leading spaces on each line (e.g. `"   asados.db"` instead of
  `"asados.db"`), which silently broke pattern matching and let
  `asados.db` get committed repeatedly. If `.gitignore` seems not to be
  working, verify with `git check-ignore -v <file>` before assuming
  anything else is wrong.
- **`__pycache__/*.pyc` were once committed here and have since been
  removed** — the ignore rule was added after they were first tracked,
  and gitignore never retroactively untracks what git already knows
  about. `git ls-files` is clean as of the 1.7.4 audit. The lesson
  still applies to the next file it happens to: `git rm --cached` is
  the fix, not editing `.gitignore` again.
- **⚠️ NEVER run `schema.sql` against a database that holds real data.**
  It runs `DROP TABLE` + `CREATE TABLE`, which means destroying a
  group's entire history — locally AND on PythonAnywhere, with
  `backups/` on the same disk as the only copy. The `init_db()`
  one-liner that used to do exactly this was REMOVED in v2.0; only
  `manage.py create-group` runs `schema.sql` now, and only on a file
  it has just checked doesn't exist. This advice used to read "any schema change requires recreating
  the DB", which was true and harmless when the database held seeded
  test data; following it literally today would be a catastrophe.
  **A schema change now ships as an additive migration script instead**
  — see `m001_add_cortes.py` (the first one, added in 1.6.0) as the
  worked example to copy: `CREATE TABLE IF NOT EXISTS` only, never
  reads `schema.sql` (that would drag the DROPs along), backs up first,
  idempotent, and prints before/after row counts for every existing
  table so you can SEE nothing was lost. `schema.sql` is now for
  creating FRESH databases only, and says so at the top. The
  `new-migration` skill (`.claude/skills/new-migration/`) holds the
  step-by-step procedure and a template that already does all of this.
- **The session cookie's `Secure` flag is set CONDITIONALLY, and
  failing to detect is the safe direction.** A `Secure` cookie is
  never sent over `http://`, so hard-coding it True would silently
  break login on local `http://127.0.0.1:5000` — right password,
  straight back to the login page, no error explaining why. It's on
  when `PYTHONANYWHERE_DOMAIN` or `ASADOS_HTTPS` is visible in the
  environment, off otherwise. **Confirm it actually applied from the
  browser** (DevTools → Application → Cookies → the `session` row's
  Secure column), not by reasoning about the environment; if it's
  empty, set `ASADOS_HTTPS=1` on the Web tab and Reload.
- **Backup filenames are second-resolution and so can collide.**
  `brasa/backup_db.py` appends `-2`, `-3` when a name is already taken. The
  1.7.4 audit found five backups in one second all writing to a single
  file, silently overwriting each other — so a burst of activity was
  protected by fewer snapshots than the file list suggested. Keep any
  new naming scheme matching the `asados_*.db` glob that
  `_prune_old_backups()` looks for, or retention stops seeing them.
- **`index()` fetches participants and Tipo de Carne for the WHOLE
  PAGE in two queries, not two per asado.** It used to do the latter,
  with a comment saying it was fine for Phase 1 and could be optimised
  later; the 1.7.4 audit measured "later" at 68 queries for one page
  of 30 asados, now 10. This is the heaviest page in the app AND the
  one you land on right after saving an asado, so its latency is
  exactly what a user reads as "did that work?" just before tapping
  submit again. The `IN (...)` placeholders are built from
  `len(asado_ids)` and the ids come from the previous query — never
  from anything submitted. There is a test asserting the batched
  version returns byte-identical data to the per-asado one, on every
  filter combination including the empty result.
- **`VERSION` (`app.py`) is a THIRD manually-bumped place, alongside
  `CHANGELOG.md` and the git tag.** It's shown in the small footer on
  every page (see below) via `inject_version()`. Nothing automatically
  keeps these three in sync — check `VERSION` specifically before
  tagging a release, or the footer will silently show a stale number
  even after `CHANGELOG.md`/the tag have moved on.
- **Stray empty files/folders** (e.g. `download`, `next fix`) have
  appeared in the repo a few times, likely from drag-and-drop actions
  on the GitHub web UI rather than local Git commands. Harmless, but
  clean up with `git rm` when noticed rather than assuming they're
  intentional. (`Phases` at the repo root is NOT one of these — it's a
  real, tracked file that's the source of the roadmap above.)

## Language conventions

- Code, comments, and this file: English.
- User-facing UI text and form labels: Spanish (`Nombre Asado`,
  `Fecha`, `Ubicación`, etc.) — the app's actual users are
  Spanish-speaking, so keep new UI text consistent with that.
