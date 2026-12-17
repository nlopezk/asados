# Brasa

**Brasa** (the app's name since 3.0.0; the repo and URL are still
`asados`) is a Flask + SQLite web app to track "asado" (BBQ) events among groups of
friends: who was there, what was cooked and how, and a points system per
participant. Since v2.0 one site hosts **several groups**, each with its
own members, asados and standings, completely separate from the others.

**Live deployment**: https://asados.pythonanywhere.com

> **Working on the app day to day?** [`WORKFLOW.md`](./WORKFLOW.md) is
> the step-by-step guide, organised by "I want to...": the to-do list,
> making a change, testing, releasing and deploying, data chores, and
> what to do when something goes wrong, with every command ready to copy.

> **Contributing?** Read [`CONTRIBUTING.md`](./CONTRIBUTING.md) first:
> how to set up a test group (never the real data), and the branch →
> pull request → review → merge cycle. `main` is protected; only the
> owner releases and deploys.

> **Using an AI assistant (Claude Code, etc.) on this project?** See
> [`CLAUDE.md`](./CLAUDE.md) first — it explains the *reasoning* behind
> the design decisions (the points formula, the map choice, the login
> setup, why weights are "frozen", why each group has its own database
> file) that aren't obvious from the code alone.
> [`CHANGELOG.md`](./CHANGELOG.md) says what changed and when.

## How the data is stored (v2.0+)

```
accounts.db                  <- logins, the list of groups, who's in which group,
                                and the points weights (changed in the Backoffice)
groups/parrilla-y-alma.db    <- one file per group: its asados, members, points...
groups/<another-group>.db
```

Everyone logs in on the same page; the app opens **only** the logged-in
person's group file, so one group can never see another's data. For now
each login belongs to exactly one group. Groups are created by the site
owner from the terminal (`manage.py create-group`); each group's admins then
add their own members from the app's **Configuración** page.

## How to run it locally

1. **Install Python 3** if you don't have it (python.org).
2. **Open a terminal** in this folder.
3. **Install dependencies:**
   ```
   pip install -r requirements.txt
   ```
4. **Set up the data.** On a brand-new, empty install, create the first
   group together with its first admin:
   ```
   python manage.py create-group parrilla-y-alma "Parrilla y Alma" nico "nico" "Don Nicola"
   ```
   (Only if you have an `asados.db` from before v2.0: convert it once
   with `python -m migrations.archive.to_groups`. It COPIES it into the
   new layout; `asados.db` itself is never modified.)
5. **Run the migrations** (safe any time: each one says "already
   present" if there's nothing to do). One command runs every migration
   in `migrations/`, oldest first, on accounts.db and every group, the
   same command the deploy uses:
   ```
   python manage.py migrate
   ```
6. *(Optional)* **Fill a test group with random data**, so you have
   something to click around and filter. ⚠️ It writes into the group
   you name — use a throwaway one, never a group whose standings matter:
   ```
   python manage.py create-group prueba "Prueba" prueba "prueba" "Prueba Admin"
   python manage.py seed prueba 150
   ```
7. **Run the app:**
   ```
   python app.py
   ```
8. **Open your browser** to http://127.0.0.1:5000 — you'll hit a login
   page first.

### Refreshing your local copy with the live data

The live site is always ahead of your machine (the group adds asados
there). To test against current data:

1. Download `groups/parrilla-y-alma.db` **and** `accounts.db` from
   PythonAnywhere's **Files** tab. Download them together — a group
   file without the matching `accounts.db` has nobody who can log in.
2. Locally, move your current `accounts.db` and `groups/` folder aside
   (rename them; don't delete until you're sure).
3. Put the downloaded files in their place, then run the migrations
   (step 5 above).

Never upload a local file over a live one: the live files are the
real, authoritative copy.

## Other useful commands

Every terminal job is a subcommand of `manage.py`
(`python manage.py --help` lists them, `python manage.py <command> --help`
explains one):

```bash
# Groups (site owner only — anyone with this terminal)
python manage.py groups                              # every group, its member count and export token
python manage.py rename-group <slug> "<New name>"    # the slug and file never change, only the name
python manage.py create-group <slug> "<Name>" <admin_user> <admin_password> "<Admin display name>"

# The Backoffice (/backoffice): who may open it. Site-wide, terminal only.
python manage.py staff <username> on|off
python manage.py create-staff <username> <password>  # a backoffice-only login, no group

# Add one person to a group from the terminal (group admins can also
# do this from Configuración). Usernames are unique across the whole site.
python manage.py create-user <group-slug> <username> <password> "<Name>" [admin|normal]

# On-demand backup of accounts.db + every group, into backups/
# (each group's file is ALSO backed up automatically on every new asado).
python manage.py backup [retention_days]

# Migrations: all of them (the deploy), the list, or one on a test copy.
python manage.py migrate
python manage.py migrate --list
python manage.py migrate --only 5 path/to/copy.db

# Photos on Cloudinary that no asado points at (--delete to remove them).
python manage.py cleanup-fotos [--delete]

# After editing the cow diagram (tools/cow/vaca_svg.svg) in Inkscape:
# check that every cut still has exactly one correctly-named region,
# then regenerate the partial the app actually renders. Never edit
# templates/_cow_svg.html by hand — this overwrites it.
python tools/cow/check_cow_svg.py tools/cow/vaca_svg.svg
python tools/cow/build_cow_partial.py
```

## Project structure

```
As_app/
├── app.py                  <- Flask routes, login/session logic (PythonAnywhere imports this)
├── manage.py               <- EVERY terminal job: migrate, backup, groups, users, seed...
├── brasa/                  <- The app's own modules (no Flask in most of them)
│   ├── accounts.py             (logins, groups, memberships: the ONE place "which group?" is decided)
│   ├── config.py               (the points FORMULA + the beef cuts; weights live in the backoffice)
│   ├── asado_record.py         (THE place an asado is saved/edited/deleted)
│   ├── activity_log.py         (the "who changed what" log + edit diffs)
│   ├── ajustes.py              (scoring settings: options + weights - read, review, save)
│   ├── ajustes_perfil.py       (the profile's levels and badges, and their wording)
│   ├── backoffice.py           (the staff-only /backoffice routes)
│   ├── standings.py            ("who's ahead": totals, shared places, order - #14)
│   ├── formatting.py           (Spanish months, decimal commas)
│   ├── profiles.py, badges.py  (the Perfil page's numbers and badges - #34)
│   ├── wrapped.py              (Brasa Wrapped, calculated live - #39)
│   ├── calculadora.py          (Calculadora de Asado: its parameters and its maths)
│   ├── fotos.py                (photos on Cloudinary: signing, URLs, checks - #28)
│   ├── backup_db.py            (safe SQLite snapshots, automatic + `manage.py backup`)
│   └── commands/               (what manage.py runs: groups, users, seed, fotos_cleanup)
├── migrations/             <- Schema changes for EXISTING databases, run by `manage.py migrate`
│   ├── __init__.py             (the runner: finds mNNN_*.py, runs them in order)
│   ├── engine.py               (what every migration does: backup, one transaction, row counts)
│   ├── m001_add_cortes.py ... m007_add_perfil_ajustes.py  (one file per change, numbered)
│   └── archive/to_groups.py    (v2.0's one-time conversion; not part of the deploy run)
├── db/
│   ├── schema.sql              (tables of a group's database - only ever for a NEW, empty group)
│   └── accounts_schema.sql     (tables of accounts.db - never drops anything)
├── tools/cow/              <- The cow drawing: vaca_svg.svg (edit in Inkscape) + its build/check scripts
├── requirements.txt        <- Python packages needed
├── WORKFLOW.md             <- Step-by-step guide: what to do, and the commands for it
├── CLAUDE.md               <- Context/decisions notes (the "why") — see above
├── CHANGELOG.md            <- What changed, per version
├── GLOSSARY.md, docs/      <- Words, brand, ADRs (decisions), research notes
├── Phases                  <- The original roadmap this was built against
├── secret_key.txt          <- Auto-generated on first run. NEVER commit (gitignored)
├── cloudinary.txt          <- Photo storage credentials, one per machine (gitignored)
├── accounts.db             <- Logins + groups (gitignored)
├── groups/                 <- One database per group (gitignored)
├── asados.db               <- The pre-v2.0 database; kept untouched as a fallback (gitignored)
├── backups/                <- Snapshots: backups/<group-slug>/ and backups/accounts/ (gitignored)
├── templates/              <- HTML pages (Jinja2)
│   ├── base.html               (shared layout: navbar, footer)
│   ├── login.html              (login form)
│   ├── index.html              (home: list of asados, with filters)
│   ├── new_asado.html          (create-asado page)
│   ├── view_asado.html         (asado detail; edit in place; admin sees delete)
│   ├── _asado_form.html        (shared create/edit form fields + live points preview)
│   ├── _location_picker.html   (shared address autocomplete + Leaflet map modal)
│   ├── _icons.html             (the app's line icons: icon("name") macro, Lucide, ISC)
│   ├── _brand.html             (the Brasa "B" in the header, from static/brand/)
│   ├── _cow_diagram.html       (interactive cow: caption + hover/click behaviour)
│   ├── _cow_svg.html           (GENERATED from tools/cow/vaca_svg.svg — do not edit by hand)
│   ├── cortes.html             (beef-cut reference page)
│   ├── herramientas.html       (the tools page: one card per tool)
│   ├── calculadora.html        (how much meat, charcoal, bread and drinks to buy)
│   ├── profile.html            (a person's profile: points, level, badges, history - #34)
│   ├── resumen.html            (standings table, sortable + filterable)
│   ├── wrapped.html            (Brasa Wrapped: full-screen cards + the Boleta image)
│   ├── base_asados.html        (flat spreadsheet view + CSV export)
│   ├── ubicaciones.html        (reusable saved-locations pool)
│   ├── activity_log.html       (who created/edited/deleted what, and when)
│   └── config.html             (profile settings + admin user management)
├── static/
│   ├── style.css           (all the visual styling, following docs/brand/BRAND.md)
│   ├── wrapped.css         (the /wrapped page only, loaded by wrapped.html)
│   ├── favicon.svg         (browser-tab icon: the Brasa B on burgundy)
│   └── brand/              (served copies of the logo masters - never edit, copy over)
└── .claude/skills/         <- Claude Code skills (development only, never served)
    ├── smoke-test/             (smoke_test.py: checks the whole app on throwaway data)
    ├── new-migration/          (schema-change procedure, template, compare_schema.py)
    └── release/                (release checklist + release_check.py)
```

## Features

- **Groups** — one site, many separate competitions. Each group has its
  own database file, members, asados, points, saved locations and
  activity log; nothing is shared between groups. The header shows
  which group you're in.
- **Fotos** — every asado can hold a gallery of up to 30 photos, added
  while creating it or later from its page (on a phone, straight from
  the camera). Photos are shrunk on the phone (which also strips their
  GPS location) and stored on Cloudinary, not on the server; the home
  cards show each asado's first photo. Needs a `cloudinary.txt` on the
  server (see WORKFLOW.md 8.6); without it photos are simply off.
- **Login** — session-based username/password, one login page for
  everyone. No public sign-up: accounts are created by a group's admin
  (in-app) or via `manage.py create-user`. Roles are `admin` or `normal`, **per
  group**. Usernames are unique across the whole site.
- **Asados** — date, name, description, one or more meat types, cooking
  method, surface, venue, an optional address/map pin, headcount and total
  weight. Any member can add or edit any of their group's asados;
  **deleting is admin-only**.
- **Points** — calculated per participant from the formula in `config.py`
  and the weights set in the Backoffice (the same for every group, for
  now), then **frozen**: changing a weight later never rewrites history.
- **Backoffice** (`/backoffice`, staff only) — where the points weights
  are changed: every option of every scored variable, its weight, added
  or retired, each change reviewed (old → new) before it applies and
  kept in a change log. Its **Perfil** section does the same for the
  profile's levels and badges. Everyone who isn't staff gets "not found".
- **Calendar** — on the home page, between the group summary and the
  list: a month grid (Monday first) with each asado's name on its day,
  arrows to change month, and a "+" on every day to add an asado on that
  date. On a phone it becomes a list of the month's asados.
- **Planned asados** — an asado can be added ahead of time. Dated in the
  future it's *Planificado* and earns no points; once its date has come,
  the next save by any member (the "Confirmar asado" button) confirms it
  and its points count. Overdue plans are listed at the top of the home
  page. See `GLOSSARY.md` and `docs/adr/0001-planned-asados-score-on-confirmation.md`.
- **Brasa Wrapped** (`/wrapped`) — twice a year, a summary in
  full-screen cards, like a phone story: first the group's (numbers,
  podium, cut, month, streak, record, place), then each member's own
  (position, role, place, cut, "yunta") and their **Boleta**, the one
  card that can be shared or downloaded as an image. June's covers the
  1st semester and can be seen 23 Jun – 22 Jul; December's covers the
  year, 24 Dec – 22 Jan. During those days a banner on the home page
  leads to it; the rest of the year `/wrapped` says when it's back.
  Calculated live from confirmed asados (no table of its own), and it
  never shows an address: only places saved in Ubicaciones, by name.
  To look at it out of season on your PC: `$env:WRAPPED_HOY="2026-12-28"; python app.py`
  (ignored on PythonAnywhere; the page then says "Fecha simulada").
- **Resumen** (`/resumen`) — the ranking for the chosen year/semester:
  the leader, everyone's place (ties share it: 1, 2, 2, 4) with podium
  medals, the gap to whoever is ahead and how they moved since the last
  asado, plus "Ver la temporada", a month-by-month replay of who passed
  whom. Then seven headline tiles (asados, total and average points,
  favourite cocción and weekday, days since the last asado, longest
  streak of consecutive days) for the whole group or one person (their
  own "Persona" filter), and the full standings table, one row per
  member with sortable columns, folded under "Tabla completa".
- **Perfil** (`/perfil`, your name in the menu) — a member's own page:
  points, level, position (ties shared), badges with their story, a
  timeline, and who they share the grill with most. "?" buttons explain
  how levels and badges work; "Perfil público" shows it as others see it.
- **Base de Asados** (`/base-asados`) — flat spreadsheet view (one row per
  participation) with a full CSV export, plus a token-gated version of
  that same export (`/export/base-asados.csv?token=...`) meant for
  Google Sheets `IMPORTDATA()` → Looker Studio dashboards. Each group
  has its own token (`manage.py groups`). See `CLAUDE.md`'s
  "Looker Studio / Google Sheets export" section for why it's
  token-gated instead of login-gated.
- **Cortes de Vacuno** — an interactive, hand-drawn Chilean beef-cuts
  diagram. Pick "Corte de Vacuno" on the asado form and the cow
  appears: hover or tap a region to see the cut's name, click to
  record it. `/cortes` shows the same diagram as a read-only
  reference, plus the icon legend for the other meat types. The cuts
  are descriptive only — **they never affect points**.
- **Calculadora de Asado** (`/calculadora`, under Herramientas in the menu) — how
  much meat to buy, split by type, plus charcoal, bread, drinks, salad
  and salt, from the number of guests and the kind of asado. Its
  numbers all live at the top of `calculadora.py`; version 1 uses the
  rules of Corrales del Sur's public calculator. Saves nothing, never
  affects points.
- **Ubicaciones** (`/ubicaciones`, from Config) — a reusable pool of saved places to
  quick-fill the asado form, so a recurring spot doesn't need retyping.
- **Registro de Actividad** (`/actividad`) — who created, edited, or deleted
  each asado, with a field-by-field diff of every edit.
- **Automatic backups** — every new (or newly confirmed) asado triggers a
  safe SQLite snapshot of that group into `backups/<group-slug>/`.
- **Mobile-friendly** — responsive layout; the navbar collapses to a ☰ menu
  on narrow screens.

## Deploying an update

There's no CI/CD. Deploying is a short manual checklist in a
PythonAnywhere **Bash console**, plus one button on the **Web** tab.

> **The first deploy after the Dec 2026 reorganisation** (the release
> that added `manage.py`) is pulled onto a server that doesn't have
> `manage.py` yet, so ITS step 1 is the old `python3 backup_db.py`.
> Every deploy after that uses the steps exactly as written below. The
> WSGI file needs no change: `app.py` stayed where it was.

The live site runs against its own `accounts.db` and `groups/` on
PythonAnywhere's disk — **completely separate files** from your local
ones, holding the real entries. Nothing below ever overwrites them;
they're gitignored, so `git pull` cannot touch them.

### The four steps

```bash
# 1. Go to the code and take a backup before anything else (accounts.db
#    and every group). The migrations back up too, but this one is
#    yours: it costs a second and it is the thing you will want if a
#    deploy ever goes sideways.
cd ~/asados
python3 manage.py backup

# 2. Pull the new code. This does NOT restart the site — the old code
#    keeps serving visitors while you finish the remaining steps.
git pull

# 3. Apply any schema changes. This runs EVERY migration in
#    migrations/, oldest first, on accounts.db and on every group's
#    database, on every deploy. Each is additive and idempotent: one
#    that has already been applied says "already present" and changes
#    nothing. That is the point - there is nothing to work out about
#    whether this particular release "needs" one. It stops at the
#    first one that fails.
python3 manage.py migrate
```

**4. Click "Reload" on the Web tab.** The new code goes live here, and
only here.

### Why the order matters

**Reload last.** Reloading before step 3 would put new code live
against databases that don't have the new table yet — every asado
page would throw `no such table` until the migration caught up. Pulling
and migrating while the *old* code is still serving means visitors
never see a broken page.

### What step 3 prints, and what to look for

Each migration reports every table's row count before and after, once
per database, so you can see with your own eyes that nothing was lost:

```
asado_cortes was ALREADY present — this run changed nothing.

table                      before    after   status
------------------------------------------------------------
users                           6        6   ok
asados                        312      312   ok
participations                348      348   ok
...
------------------------------------------------------------
Migration OK: asado_cortes present, every existing table untouched.
```

Your live numbers will be **bigger than your local ones** — that's
expected; the migrations compare before against after, not against any
fixed number. The very last line should be
`All N migrations OK on every database.`

If it says `STOPPED at migration NNN` instead, **stop and do not
Reload.** Restore from the backup path that migration printed.

### Checking it worked

1. Open https://asados.pythonanywhere.com — the small version number in
   the page footer should match `VERSION` in `app.py`.
2. If it shows the *old* version, the Reload didn't take. Reload again.
3. If a style change looks missing, hard refresh (Ctrl/Cmd+Shift+R).
   The stylesheet is cache-busted by that same version number, so this
   is rare, but a browser can still hold an old copy.

### Adding a new group on the live site

No deploy needed — just a Bash console:

```bash
cd ~/asados
python3 manage.py create-group los-del-sur "Los del Sur" pedro "a-real-password" "Don Pedro"
```

Give Pedro his username and password; he logs in at the same address
as everyone else and adds his group from **Configuración**. No Reload
needed — the app finds new groups on its own. `python3 manage.py
groups` shows the group's export token if they want the Google Sheets
link.

### Things not to do on the server

- **Never delete or replace `accounts.db` or anything in `groups/`.**
  They ARE the live data. `accounts.db` alone is every login on the
  site; a group's file is that group's whole history.
- **Never run `db/schema.sql` by hand against an existing file.** It
  starts with `DROP TABLE`. `manage.py create-group` is the only thing
  that should ever run it, and it refuses to touch a file that exists.
  (The old `init_db()` one-liner is gone for exactly this reason.)
- **Don't run `manage.py seed` against a real group.** Random
  asados count in the standings like real ones.
- **Don't run `tools/cow/build_cow_partial.py`.** The file it generates
  (`templates/_cow_svg.html`) is committed, so the server already has
  it. That script is for your machine, after editing the drawing.
- **Don't `pip install` unless `requirements.txt` actually changed.**
  It normally doesn't — the app needs only Flask plus the Python
  standard library.

See `CLAUDE.md`'s Phase 6 section for how the deployment is wired up
(paths, virtualenv, the WSGI file's `chdir`).

## The 1.x to 2.0 upgrade (done, Oct 2026)

v2.0 converted the single `asados.db` into the groups layout; the live
site's data became the group **"Parrilla y Alma"**. It is done on every
machine that matters. The script is kept in
`migrations/archive/to_groups.py` (`python -m migrations.archive.to_groups
[--verify]`), outside the deploy run, and its step-by-step procedure is
in this README's history (`git show v3.4.0:README.md`). Leave
`asados.db` where it is as the 1.x fallback; it still contains old
password hashes, so don't move it anywhere shared.

## Git release workflow

Use **`/release`** in Claude Code. It runs the safety checks and the
smoke test, bumps the version in all four places (`VERSION` in `app.py`,
`CHANGELOG.md`, the "Currently at" line in `CLAUDE.md`, and the git
tag), and asks before committing, tagging and pushing. The full
walkthrough, including the PythonAnywhere half, is
[`WORKFLOW.md` section 7](./WORKFLOW.md#7-release-and-deploy).

By hand, the shape is below. **Stage files by name, never `git add .`**:
this repo is public, and `git add .` is how the group's real data
nearly got published twice.

```bash
python .claude/skills/release/release_check.py 2.1.1   # all four places agree, no data files staged
git add -- app.py CHANGELOG.md CLAUDE.md <the files you changed>
git commit -m "v2.1.1: what changed"
git tag -a v2.1.1 -m "v2.1.1: what changed"
git push
git push origin v2.1.1
```
