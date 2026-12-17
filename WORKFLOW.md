# Workflow: what to do, step by step

Your checklist for working on this app. When you forget how something
goes, start here. Every command is copy-paste ready and labelled with
**where** to type it:

| Label | Where that is |
|---|---|
| **Claude** | The Claude Code chat in VS Code. Commands start with `/`. |
| **PowerShell** | A terminal on your PC, opened in this folder (`D:\jackie\As_app`). In VS Code: *Terminal → New Terminal*. |
| **PythonAnywhere** | A **Bash console** on pythonanywhere.com (*Consoles → Bash*), logged in as `asados`. |

Commands are `python` on your PC and `python3` on PythonAnywhere.

**About Claude command names.** Some commands are built into Claude
Code (`/code-review`, `/security-review`, `/simplify`, `/run`), some are
this project's own (`/smoke-test`, `/new-migration`, `/release`), and
the rest come from the **mattpocock-skills** plugin, whose full names
start with `/mattpocock-skills:`, e.g. `/mattpocock-skills:triage`.
This guide always writes the full name. You don't have to type it all:
type `/` and the first letters (`/tri`) and the menu completes it.
Watch out for **two different "code-review"s**: the built-in one and
`/mattpocock-skills:code-review` (see 4.3).

> **Not sure which command or skill fits?** In Claude, type
> `/mattpocock-skills:ask-matt` and describe what you want to do, or
> just describe it in plain words. Claude knows this project's procedures.

---

## Quick index: "I want to..."

| I want to... | Go to |
|---|---|
| Start working for the day | [1](#1-start-a-session) |
| See what's on the to-do list / add an idea or bug | [2](#2-the-to-do-list-github-issues) |
| Build a feature or fix a bug | [3](#3-make-a-change-with-claude) |
| Check that nothing broke | [4](#4-check-review-debug-improve) |
| Review, debug or improve the code, app or schema | [4.3](#43-review-is-this-code-right) |
| Change how something looks, or put in a new logo from the committee | [4.8](#48-changing-how-it-looks-the-brasa-brand) |
| Give Claude a book, PDF, webpage or another project to learn from | [4.9](#49-giving-claude-reading-material-books-pdfs-webpages-repos) |
| Change the database (new table/column) | [5](#5-changing-the-database-shape) |
| Save my work without releasing | [6](#6-save-your-work-commit-without-a-release) |
| Put a new version on the live site | [7](#7-release-and-deploy) |
| Get the live data onto my PC, back up, add a person or group | [8](#8-data-chores) |
| Set up photos (Cloudinary), or clean up leftover photos | [8.6](#86-photos-cloudinary) |
| Change the Calculadora de Asado's numbers (grams per person, meat split...) | [8.7](#87-the-calculadora-de-asados-numbers) |
| Change a points weight, add or retire an option (the Backoffice) | [8.8](#88-the-backoffice-points-weights) |
| Change the profile's levels or badges (the Backoffice) | [8.8](#88-the-backoffice-points-weights) |
| Fix something that went wrong | [9](#9-when-something-goes-wrong) |
| Remember what I must never do | [10](#10-never-do-these) |
| See every command at once | [11](#11-cheat-sheet) |
| Review and merge a partner's pull request, or work alongside them | [12](#12-working-with-a-partner-branches-and-pull-requests) |

---

## 1. Start a session

**PowerShell:**
```powershell
git status          # anything left over from last time? (should say "nothing to commit")
git switch main     # start from main...
git pull            # ...with everything merged on GitHub since last time (a partner's PRs!)
python app.py       # run the app locally -> open http://127.0.0.1:5000
```

Your local data is a snapshot from the last time you copied it down,
and the live site is always ahead of it. That's fine for development.
To test against current data, see [8.1](#81-copy-the-live-data-to-your-pc).

---

## 2. The to-do list: GitHub Issues

All ideas and bugs live at **https://github.com/nlopezk/asados/issues**,
not in `CHANGELOG.md` (that file only records what has shipped).

### 2.1 See what's there

**Claude:**
```
/mattpocock-skills:triage show me what needs attention
```

**PowerShell** (the same list, without Claude):
```powershell
gh issue list                         # all open issues
gh issue list --label needs-triage    # not looked at yet
gh issue view 5                       # read issue #5
```

### 2.2 Add an idea or a bug

The easy way. **Claude:**
```
File an issue: <describe the idea or the bug in a sentence or two>
```

Or by hand. **PowerShell:**
```powershell
gh issue create --title "Short title" --label enhancement --label needs-triage
#   (use --label bug instead of enhancement for something broken)
```

> ⚠️ **The repo is PUBLIC, so issues are too.** Never paste a real
> address, coordinates, an export token, a screenshot of real data, or
> anything from a database or CSV into an issue. Use made-up examples
> ("an asado at Calle Falsa 123").

### 2.3 What the labels mean

Every issue gets one **category** (`bug` or `enhancement`) and one **state**:

| State | Meaning | Who acts next |
|---|---|---|
| `needs-triage` | New, nobody has looked at it properly yet | You, with `/mattpocock-skills:triage` |
| `needs-info` | A question is waiting for an answer (read the issue) | You |
| `ready-for-agent` | Fully specified; Claude can build it on its own | Claude |
| `ready-for-human` | Needs your judgement, manual testing, or server access | You |
| `wontfix` | Decided not to do it (the issue gets closed) | Nobody |

`/mattpocock-skills:triage` moves issues between these states. Talk to it
in plain words, e.g. `/mattpocock-skills:triage let's look at #3`,
`... move #5 to ready-for-agent`, `... what's ready for agents?`.

Triage is for issues that arrived **raw** (ideas, bug reports). Issues
that `/mattpocock-skills:to-tickets` created (3.3) are ready already,
so don't triage those.

---

## 3. Make a change with Claude

### 3.1 The usual way (one issue, ready to build)

Once `/mattpocock-skills:triage` has marked an issue `ready-for-agent`,
start a **branch** for it, in **PowerShell** (section 12 explains why
you don't work on `main` any more):
```powershell
git switch main; git pull; git switch -c nico/5-short-description
```
Then start a **fresh** session (type `/clear` first) and run, in **Claude:**
```
/mattpocock-skills:implement #5 (use the smoke test as the test suite)
```
It fetches the issue and states its title, builds it test-first, reviews
its own work (`/mattpocock-skills:code-review`), and commits. The part in
brackets matters: this project's tests are the smoke-test script, not
pytest, so say so.

Plain words work too ("work on #5"), just with less structure. Either
way, you then look at it yourself ([4.2](#42-look-at-it-yourself)) and
release it ([7](#7-release-and-deploy)) if the group should see it.
Run `/clear` before starting the next issue: each one is self-contained,
and a fresh session thinks more clearly.

### 3.2 A bug you don't understand yet

**Claude:**
```
Diagnose this: <what you saw, on which page, and what you expected instead>
```
That loads `diagnosing-bugs`: Claude first builds one command that
shows the bug every time, and only then changes code. Details in 4.4.

### 3.3 A big or fuzzy feature (e.g. the Groups work, #8)

Do it in stages, so the decisions get made before any code is written.
**Keep steps 1-3 in ONE session** (no `/clear` in between); they build on
the same conversation:

| Step | Claude command | What happens |
|---|---|---|
| 1 | `/mattpocock-skills:grill-with-docs` + your idea | Claude interviews you until the plan is clear, writing terms and decisions to `GLOSSARY.md` / `docs/adr/` |
| 2 | `/mattpocock-skills:to-spec` | Turns that conversation into a spec issue |
| 3 | `/mattpocock-skills:to-tickets` | Splits the spec into small issues, each saying which ones it waits for |
| 4 | `/clear`, then `/mattpocock-skills:implement #N` | Builds one ticket; `/clear` between tickets |

For something too big to even plan in one session,
`/mattpocock-skills:wayfinder` charts it as a map of decision issues you
resolve over several sessions, then hands over to step 2.

### 3.4 Afterwards: learn from it

At the end of a build (and especially one that went badly), **before**
`/clear`, run in **Claude:**
```
/mattpocock-skills:retro
```
It suggests changes to the *environment* (a new automatic check, a line
in CLAUDE.md, a smoke-test case) so the same problem can't happen again.

---

## 4. Check, review, debug, improve

Sections 4.1-4.2 are for every change. 4.3-4.6 are the tools for
looking harder: reviewing, debugging, improving the code, and checking
the database. 4.7 says how often to use which.

### 4.1 The smoke test

Claude runs this itself after making changes, but you can too.

**PowerShell:**
```powershell
python .claude/skills/smoke-test/smoke_test.py          # quick: ~80 checks, a few seconds
python .claude/skills/smoke-test/smoke_test.py --all    # full: + your real data (a COPY) + phone/desktop layout
```

- The last line says `SMOKE TEST PASSED` or `FAILED`. Each failure is
  listed at the bottom with what it expected and what it got.
- It **never touches your real data**, and it proves this: the
  "byte-identical" check at the end compares your real files before
  and after the run.
- `--all` prints a folder of screenshots (375px phone, 1600px desktop).
  Open a couple and look at them.

### 4.2 Look at it yourself

**PowerShell:** `python app.py`, then open http://127.0.0.1:5000. Click
through whatever changed, and check it on a phone-sized window too
(browser DevTools → the phone icon). If the change touches styles and
looks unchanged, hard refresh with **Ctrl+Shift+R**.

Or let Claude do the clicking. **Claude:** `/run`: it starts the app and
drives it in a browser to see the change working.

**The Brasa Wrapped out of season.** `/wrapped` only opens 23 Jun – 22 Jul
and 24 Dec – 22 Jan. To see it on another day, start the app with a
pretend date (it only affects the Wrapped, and only on your PC):

**PowerShell:** `$env:WRAPPED_HOY="2026-12-28"; python app.py`

The banner and `/wrapped` then show "Fecha simulada: 2026-12-28". Close
that PowerShell window (or `Remove-Item Env:WRAPPED_HOY`) to go back to
the real date. `/wrapped?s=5` opens on card 5 and `?quieto=1` turns the
animations off - handy for screenshots.

### 4.3 Review: "is this code right?"

All in **Claude**:

| Command | What it does | Use it when |
|---|---|---|
| `/code-review high` | **Built into Claude Code.** Hunts for **correctness bugs** in your uncommitted changes. Depth goes `low` → `medium` → `high` → `max`; add `--fix` to apply the fixes. Can also take a file: `/code-review high app.py`. | Before every commit of real code |
| `/mattpocock-skills:code-review since v2.0.1` | **From the plugin.** Two checks side by side: does the code follow the rules written in CLAUDE.md, and does it do what the GitHub issue asked for? Needs a starting point ("since v2.0.1", "since main"). | After an issue was built, to check it matches the issue |
| `/security-review` | Security review of the changes on the current branch | Anything touching login, the export token, CSRF, forms, or file paths |

### 4.4 Debug: "something's broken"

| Where | Command | Use it when |
|---|---|---|
| **Claude** | `Diagnose this: <what you saw, where, and what you expected>` | A bug you don't understand. It loads `diagnosing-bugs`, which refuses to guess: first it builds one command that shows the bug every time (a test, a request, or a browser script), then fixes the bug and keeps that command as a regression check. Use made-up data in the description, never real data. |
| **PowerShell** | `python .claude/skills/smoke-test/smoke_test.py --all` | First look at "what's broken?": the whole app in about a minute |
| **PythonAnywhere** | *Web* tab → **Log files** → **Error log** | The live site shows an error. Paste the last lines into the "Diagnose this" request. |

After the fix, run `/mattpocock-skills:retro` in the same session (3.4).

### 4.5 Improve: "make the code better"

| Command (in **Claude**) | Use it when |
|---|---|
| `/mattpocock-skills:improve-codebase-architecture` | A spare moment for upkeep. It looks at the files that change most often and writes an **HTML report** (in your temp folder, not the repo) with before/after diagrams of restructurings that would make the code easier to change and to test. Pick one, and it becomes an idea for `/mattpocock-skills:grill-with-docs` (3.3). |
| `/simplify` | Tidies code you just changed (duplication, needless complexity, missed reuse). It cleans up; it doesn't hunt bugs. |
| `/mattpocock-skills:retro` | After a build or a bug fix (3.4) |

### 4.6 The database (schema)

| Where | Command | Use it when |
|---|---|---|
| **PowerShell** | `python .claude/skills/new-migration/compare_schema.py` | "Do my real databases still match `db/schema.sql`?" Read-only and safe any time. This is what found the missing UNIQUE rule in 2.0.1. |
| **Claude** | `/new-migration <what to change>` | Actually **changing** the database shape (section 5). Never change it any other way. |
| **Claude** | `/mattpocock-skills:domain-modeling` | When the problem is the **words**: e.g. "account", "member" and "user" mean three different things in this app. It writes the agreed meanings to `GLOSSARY.md`. |

### 4.7 A typical rhythm

| When | Do |
|---|---|
| Every change | Smoke test (4.1), then `/code-review high` before committing |
| After building an issue | `/mattpocock-skills:code-review since <last tag>`, then `/mattpocock-skills:retro` |
| Before a release | `/security-review` if login, tokens, forms or file paths changed. `/release` runs the full smoke test itself. |
| Every few weeks | `/mattpocock-skills:improve-codebase-architecture` and `compare_schema.py` |

### 4.8 Changing how it looks (the Brasa brand)

The app follows `docs/brand/BRAND.md` (colours, fonts, logo). Since 3.0.0
it's live, so any visual change is checked against it.

| I want to... | Do |
|---|---|
| Change a colour, font or size | Ask Claude, and say "following BRAND.md". Colours go through the variables at the top of `static/style.css`, never a colour code in a rule. The smoke test (4.1) fails if one slips in. |
| Put in a NEW logo the committee sent | Put the new SVGs in `docs/brand/logo/` (same file names), then copy the ones the app uses over the copies in `static/brand/` (**PowerShell**): `Copy-Item docs\brand\logo\brasa-isotipo-cuero.svg, docs\brand\logo\brasa-logo-burdeo.svg static\brand\`. Then ask Claude to rebuild `static/favicon.svg` from the new B. The smoke test checks the copies are identical to the masters. |
| Check a change at phone and desktop size | `python .claude/skills/smoke-test/smoke_test.py --browser` (PowerShell): it prints a folder of screenshots at 375px and 1600px. |
| Change the navbar (add/remove/rename a link) | Tell Claude: the navbar's breakpoint (1260px) must be **re-measured**, not guessed. |

### 4.9 Giving Claude reading material (books, PDFs, webpages, repos)

The **original** goes in the `references` folder on your PC; Claude
writes a short **note** about it in `docs/research/`, and that note is
what gets committed and reused. Full details: `docs/research/README.md`.

| I want to give Claude... | Do |
|---|---|
| A PDF or book | Put the file in `references/books/`, then in **Claude**: `Read references/books/<file>.pdf and write a research note on <what you want from it>.` |
| A webpage | In **Claude**: `Save <URL> to references/web and write a research note on it.` |
| Another GitHub project | In **Claude**: `Clone <URL> into references/repos and write a research note on <what to learn from it>.` |
| Something it read before | Just ask. Claude reads the note in `docs/research/` first. |

- **Never commit anything in `references`.** Git already ignores it,
  because the repo is public and books are copyrighted.
- **Back up `references` to the NAS now and then.** Git won't, and the
  color book's PDF was lost this way once.
- The new note goes on a branch and a pull request like any change (6, 12).

---

## 5. Changing the database shape

New table, new column, new index, or a new rule like "must be unique":

**Claude:**
```
/new-migration <what you want, e.g. "add a photos table for asado pictures">
```

Claude writes `db/schema.sql` (for new groups) **and** a numbered file
in `migrations/` (e.g. `m008_add_fotos.py`, for existing databases) and
tests it on copies. There is no list to add it to: `manage.py migrate`
finds it by its number. Your part:

- **Say yes or no** when it asks to run the migration on your local
  real data.
- **On release day**, the migration runs on the server as part of
  [7.2](#72-your-part-on-pythonanywhere).

To check that the databases still match `db/schema.sql` (they should
report "identical"), run in **PowerShell**:
```powershell
python .claude/skills/new-migration/compare_schema.py
```

---

## 6. Save your work (commit) without a release

Since a partner joined, **`main` only changes through pull requests**
(it's protected on GitHub). Your work goes on a branch, like theirs -
so they see what you change, and conflicts show up in the pull request
instead of surprising anyone. Full picture in
[12](#12-working-with-a-partner-branches-and-pull-requests).

**Claude:**
```
Commit this on a branch and open a pull request
```

By hand. **PowerShell:**
```powershell
git switch -c nico/what-it-is            # if you're not on a branch already
git status                               # see what changed
git add -- WORKFLOW.md README.md         # name each file - NEVER "git add ." (see 10)
git commit -m "Docs: what changed"
git push -u origin nico/what-it-is
gh pr create --fill                      # opens the pull request
```
Then merge it yourself when you're happy: as the owner you can skip the
approval rule (`gh pr merge --squash --admin`, or the "merge without
waiting" box on GitHub). Docs and skills don't need a release; anything
the group SEES does ([7](#7-release-and-deploy)).

---

## 7. Release and deploy

### 7.1 Your part on your PC

**First, on `main` with everything merged:** merge the pull requests
that should go into this release (yours and your partner's, section 12),
then in **PowerShell**: `git switch main; git pull`. A release is cut
from `main` only; the release check refuses to run from a branch or from
a `main` that's behind GitHub.

**Claude:**
```
/release
```
(Or `/release 2.1.1` if you already know the number.) Claude:

1. checks that no data files or secrets would be committed, and runs
   the full smoke test,
2. suggests the version number:
   - **patch** (2.1.0 → 2.1.1): fixes only
   - **minor** (2.1 → 2.2): new features, or a visibly new look (2.1.0 was the UI refresh)
   - **major** (→ 3.0): a change in how the whole app is structured or deployed
3. updates it in all four places (`app.py`, `CHANGELOG.md`, `CLAUDE.md`,
   and the git tag) and writes the CHANGELOG entry **for you to review**,
4. **asks you** before committing, tagging and pushing,
5. prints the exact server commands below, and offers to close the
   issues the release fixed.

### 7.2 Your part on PythonAnywhere

**PythonAnywhere** (Bash console):
```bash
cd ~/asados
python3 manage.py backup        # 1. your own backup first
git pull                        # 2. new code arrives (the site keeps running the OLD code)
python3 manage.py migrate       # 3. EVERY migration, every database, oldest first
```
**Only the first time after the Dec 2026 reorganisation** (the release
that added `manage.py`): the server doesn't have `manage.py` before the
pull, so that day step 1 is `python3 backup_db.py`. Steps 2 and 3 as
written. After that, always the block above.

**Read the migrate output.** Every database must end with
`Migration OK` or say everything was ALREADY present, and the last line
must be `All N migrations OK on every database.` **If it says FAILED or
STOPPED: don't Reload.** Read [9.1](#91-a-migration-says-failed-or-stopped).

**Then:** *Web* tab → green **Reload** button. That's the moment the new
version goes live.

### 7.3 Check it

1. Open https://asados.pythonanywhere.com. The small number in the
   footer must show the new version.
2. Old number? Click Reload again.
3. Looks unchanged? Hard refresh (Ctrl+Shift+R).
4. Tell Claude "it's deployed": it can confirm the live version and
   close the issues this release fixed.

**Why this order:** pulling doesn't restart the site, so visitors keep
getting the old, working version while you run the migrations. Reload
comes last, so nobody ever hits new code before its database is ready.

---

## 8. Data chores

### 8.1 Copy the live data to your PC

1. On PythonAnywhere, *Files* tab: download `asados/accounts.db` **and**
   `asados/groups/parrilla-y-alma.db`, both together (a group file
   without its `accounts.db` has nobody who can log in).
2. On your PC, **rename** (don't delete) your current `accounts.db` and
   `groups` folder, e.g. to `accounts_old_2026-10-22.db` and `groups_old_2026-10-22`.
3. Put the downloaded files in their places, then run every migration
   from [7.2](#72-your-part-on-pythonanywhere), in **PowerShell**, with `python`.

**Never upload your PC's files to the live site.** The live files are the real copy.

### 8.2 Back up on demand

Every new asado already triggers an automatic backup of that group.
Backups are kept 14 days, in `backups/<group>/`. For an extra one
before something risky, run in **PowerShell** (or **PythonAnywhere**
with `python3`):
```powershell
python manage.py backup
```
These backups sit on the same disk as the data, so they don't protect
against losing the whole server (that's issue #2).

### 8.3 Add a person to a group

The group's admin does it on the site: **Configuración → Crear Nuevo
Usuario**. Or from a terminal, in **PythonAnywhere**:
```bash
python3 manage.py create-user parrilla-y-alma <username> <password> "<Display Name>" normal
```
(`admin` instead of `normal` for an admin. Usernames are unique across the whole site.)

### 8.4 Create a new group

**PythonAnywhere** (no Reload needed):
```bash
cd ~/asados
python3 manage.py create-group <slug> "<Group Name>" <admin_username> <admin_password> "<Admin Display Name>"
#   e.g.  python3 manage.py create-group los-del-sur "Los del Sur" pedro "a-real-password" "Don Pedro"
python3 manage.py groups          # all groups, member counts, export tokens
```
The slug is the group's permanent short id: lowercase letters, digits
and single hyphens. It can never change; the display name can
(`python3 manage.py rename-group <slug> "<New Name>"`).

### 8.5 The Google Sheets / Looker Studio link

Each group has its own export token. Find it in **PythonAnywhere** with
`python3 manage.py groups`, then put this formula in a Sheet cell:
```
=IMPORTDATA("https://asados.pythonanywhere.com/export/base-asados.csv?token=PASTE_TOKEN_HERE")
```
Treat the token like a password: anyone with that link can read the
group's data.

### 8.6 Photos (Cloudinary)

Photos are stored on Cloudinary, not on PythonAnywhere (why: ADR 0003).
The app needs a small file, `cloudinary.txt`, next to `app.py`, with the
account's three values. **It's a secret, like `secret_key.txt`**: never
commit it, paste it into an issue, or show it in a screenshot. Without
it, photos are simply switched off (no buttons, nothing breaks).

**Set it up once** (the account is for the app, not a personal one):
1. Sign up at cloudinary.com (free plan, no credit card).
2. Dashboard → **API Keys**: copy the **Cloud name**, **API Key** and
   **API Secret**.
3. Create `cloudinary.txt` with exactly this shape:
   ```
   cloud_name = PASTE_CLOUD_NAME
   api_key = PASTE_API_KEY
   api_secret = PASTE_API_SECRET
   ```
   - **On PythonAnywhere:** Files tab → `/home/asados/asados/` → New
     file `cloudinary.txt`, paste, Save, then **Reload** on the Web tab.
   - **On your PC** (optional, to test photos locally): same file in this
     folder. Photos from your PC go to `brasa/dev/...` on Cloudinary and
     never mix with the live ones (`brasa/live/...`).

**Leftover photos** (from an asado deleted while Cloudinary was down, or
photos chosen on a form that was never saved): in **PythonAnywhere**,
```
python3 manage.py cleanup-fotos             # lists them, changes nothing
python3 manage.py cleanup-fotos --delete    # lists, asks, then deletes
```
It ignores anything uploaded in the last 24 hours (someone may be
filling in a form right now).

### 8.7 The Calculadora de Asado's numbers

The calculator (**Herramientas** in the menu, then **Calculadora de Asado**) takes all
its numbers from **one block at the top of `calculadora.py`**, called
PARÁMETROS: grams per person, how much women and children count, the
split between meats, charcoal, bread, drinks, salad and salt. The
first version uses Corrales del Sur's numbers
(`docs/research/corralesdelsur-calculadora-de-asado.md`).

To change them, in **Claude**:
```
Change the Calculadora's parameters: <e.g. 500 g per person for a plated lunch, children count 0.6>
```
or edit that block yourself, then run the smoke test (4.1). The smoke
test checks the calculator against fixed examples, so it **will fail
after a change on purpose**: Claude updates those examples in the same
change. Nothing is saved and nothing affects points, so a change here
is safe to deploy like any code change (7).

### 8.8 The Backoffice (points weights)

The points **weights** (how much "Gas", "Disco" or "Comensal" is worth)
are no longer in `config.py`. You change them on the website, in the
**Backoffice**: a staff-only part of the site. The **formula** itself is
still in `config.py`, and only Claude/you change it in code.

**Once, to let yourself in** (on **PythonAnywhere**, for the live site;
the same command in **PowerShell** with `python` for your PC):
```bash
python3 manage.py staff nlopezk on
```
Then on the site: **Config** → **Abrir el backoffice** (or go to
`/backoffice`). For a developer who only needs the backoffice, with no
group: `python3 manage.py create-staff <username> <password>`.
Nobody else even sees that the address exists (they get "not found").

**Changing something** (Backoffice → **Puntos**):
1. Change the weights in one table (a comma or a point both work, 0 to
   10, up to 2 decimals), untick **Activa** to retire an option, or open
   "Agregar una opción" under a table.
2. **Revisar cambios** shows old → new. Nothing is saved yet.
3. **Confirmar**. It applies at once, in every group.

Good to know:
- **Old asados never change.** Each keeps the weights it was saved
  with. Planned asados take the new weights when they're next saved
  (for example, when confirmed).
- **Retire, don't delete.** A retired option disappears for new asados.
  Old asados that use it keep it. You can tick **Activa** again anytime.
- Names can't be changed yet (they're stored in every asado).
- **Registro** lists every change: who, when, old → new. To undo,
  change it back.
- Your PC and the live site have **separate** settings. Make real
  changes on the live site. Copying the live data to your PC (8.1)
  brings them along.

**The profile's levels and badges** (Backoffice → **Perfil**): same two
steps (Revisar → Confirmar), same Registro.
- **Niveles**: each level's name and the points it starts at. The
  lowest must start at 0. Tick **Quitar** to remove one, or add one
  under the table.
- **Insignias**: each badge's name, goal (Meta), medal and icon; untick
  **Activa** to retire it. What a badge counts (asados, a cargo del
  fuego, cortes...) is chosen when you add it and can't be changed.
- **Unlike weights, this applies backwards at once.** Levels and badges
  are worked out every time someone opens a profile, so lowering a level
  or a goal gives it to everyone who already qualifies, and raising one
  takes it away. Nobody's points change.
- The profile's "?" buttons explain the levels and badges from these same
  settings, so they always match.

---

## 9. When something goes wrong

**First rule: don't panic-click.** Take a backup (`python3 manage.py backup`)
before trying fixes, then ask Claude. Describe exactly what you see and
paste any error text **without** real data in it.

### 9.1 A migration says FAILED or STOPPED

- **Don't Reload.** Visitors are still on the old code, so nothing is
  broken for them yet.
- **STOPPED** means the script refused on purpose and changed nothing.
  It prints why (e.g. two saved locations with the same name). Fix
  that on the site, then run `python3 manage.py migrate` again (the
  ones already done just say ALREADY).
- **FAILED** means it printed the path of the backup it took just
  before. Copy that path and the output to Claude.

### 9.2 The live site shows an error after a Reload

1. *Web* tab → **Log files** → **Error log**. The last lines say what
   broke. Copy them to Claude.
2. To get back to the previous version while it gets fixed, run in
   **PythonAnywhere**:
   ```bash
   cd ~/asados
   git checkout v2.0.0      # <- the PREVIOUS version's tag (see the CHANGELOG)
   ```
   then **Reload**. Every migration only ever *adds* things, so older
   code still runs fine on a newer database. When the fix is released,
   run `git checkout main` before the usual `git pull`.

   ⚠️ **Never go back to a 1.x version** (anything before `v2.0.0`).
   Those read the old `asados.db`, which stopped receiving data at the
   2.0 upgrade, so everything saved since would seem to vanish, and
   anything saved while rolled back would be lost.

### 9.3 Wrong data got saved (bad edit, deleted asado)

For a single asado, it's usually simplest to just fix it on the site,
since anyone can edit. Check **Actividad** first: it shows who changed
what, with old and new values.

To roll the whole group back to a backup (this loses everything saved
**after** that backup):

1. Write down what was added after the backup time (**Actividad** page),
   so it can be re-entered.
2. *Web* tab → **Disable** the web app. This stops anyone saving while you restore.
3. **PythonAnywhere:**
   ```bash
   cd ~/asados
   python3 manage.py backup                     # a backup of the CURRENT state, so this is undoable
   ls -l backups/parrilla-y-alma/               # pick the file from just before the problem
   cp backups/parrilla-y-alma/asados_2026-10-22_103923.db groups/parrilla-y-alma.db   # <- your chosen file
   ```
   (Group backups are named `asados_<date>_<time>.db`, newest last.)
4. *Web* tab → **Enable**, then **Reload**.

If people were **added to the group** after that backup, ask Claude
before restoring: their logins live in `accounts.db` and would point at
members that no longer exist.

### 9.4 A style change doesn't show up

Hard refresh (Ctrl+Shift+R). The stylesheet's URL changes with every
version, so this is rare, but a browser can still hold an old copy.

---

## 10. Never do these

| Never | Because |
|---|---|
| Work directly on `main` | It's protected for a reason: changes go through a branch and a pull request (section 12), so your partner sees them and conflicts surface early. Only `/release` pushes to `main` directly. |
| `git add .` or `git add -A` | It can publish the group's real data (`*.db`, the CSV, secrets) to the public repo. It nearly happened twice. Name the files, or let Claude/`/release` stage them. |
| Run `db/schema.sql` on an existing database | It starts with `DROP TABLE`, which deletes the group's whole history. Schema changes go through `/new-migration`. |
| Upload a database from your PC to PythonAnywhere | The live files are ahead of yours; you'd erase what the group added. |
| Click Reload before the migrations finish OK | New code would run against an old database and pages would error. |
| Put real data in a GitHub issue | Issues are public. |
| Run `manage.py seed` on a real group | Random asados count in the standings like real ones. |
| Edit `templates/_cow_svg.html` by hand | It's generated from `tools/cow/vaca_svg.svg`; edit the drawing and re-run `python tools/cow/build_cow_partial.py`. |
| Share an export token or `secret_key.txt` | The token opens a group's data without a login; the key forges logins. |

---

## 11. Cheat sheet

### In Claude

`mp:` below is short for `/mattpocock-skills:` (type `/` plus the
first letters and the menu fills in the rest).

| Command | Use it to |
|---|---|
| `File an issue: ...` | Add an idea or bug to the list |
| `mp:triage ...` | Review and sort the issue list (raw issues only) |
| `/clear`, then `mp:implement #N` | Build issue N in a fresh session (3.1) |
| `Diagnose this: ...` | Hunt down a bug before fixing it (4.4) |
| `mp:grill-with-docs` → `mp:to-spec` → `mp:to-tickets` → `mp:implement` | Plan and build something big (3.3) |
| `mp:retro` | After a build or fix: stop it happening again (3.4) |
| `/smoke-test` | Check the whole app still works |
| `/run` | Have Claude start and click through the app |
| `/code-review high` | Built-in bug hunt before committing (4.3) |
| `mp:code-review since vX.Y.Z` | Does the work match the issue and CLAUDE.md's rules? (4.3) |
| `/security-review` | Security pass on login/token/form changes (4.3) |
| `mp:improve-codebase-architecture` | Periodic upkeep report (4.5) |
| `/simplify` | Tidy what you just changed (4.5) |
| `mp:domain-modeling` | Pin down what a word means in this app (4.6) |
| `Read references/... and write a research note` | Feed Claude a book, PDF, webpage or repo (4.9) |
| `/new-migration ...` | Change the database shape (5) |
| `/release` | Ship a new version (then do 7.2) |
| `mp:ask-matt` | "Which of these do I need?" |

### In PowerShell (your PC, this folder)

| Command | Does |
|---|---|
| `python app.py` | Run the app at http://127.0.0.1:5000 |
| `python .claude/skills/smoke-test/smoke_test.py [--all]` | Smoke test |
| `$env:WRAPPED_HOY="2026-12-28"; python app.py` | Run the app with a pretend date for the Wrapped (4.2) |
| `python .claude/skills/new-migration/compare_schema.py` | Do the databases match `db/schema.sql`? |
| `python .claude/skills/release/release_check.py` | Pre-release safety scan (read-only) |
| `python manage.py --help` | Every terminal command (migrate, backup, groups, users, seed...) |
| `python manage.py backup` | Back up everything now |
| `python manage.py migrate --list` | The migrations, in the order they run |
| `gh issue list` · `gh issue view N` | Read the to-do list |
| `git switch -c nico/what` | Start a branch for a task (6, 12) |
| `gh pr list` · `gh pr checkout N` | See pull requests / try one locally (12) |
| `gh pr merge N --squash` | Merge an approved pull request (12) |
| `git status` | What changed? |

### On PythonAnywhere (Bash console, after `cd ~/asados`)

| Command | Does |
|---|---|
| `python3 manage.py backup` | Back up everything now |
| `python3 manage.py backup` + `git pull` + `python3 manage.py migrate` + Reload | Deploy (section 7.2) |
| `python3 manage.py groups` | Groups, member counts, export tokens |
| `python3 manage.py create-group ...` | New group (8.4) |
| `python3 manage.py staff <user> on` | Let someone into the Backoffice (8.8) |
| `python3 manage.py create-user <group> <user> <pass> "<Name>" [admin]` | New person (8.3) |

---

## 12. Working with a partner (branches and pull requests)

Augusto (`augustohechem`) contributes in parallel. His side of the
process is in **`CONTRIBUTING.md`** - send him there. This section is
yours.

### 12.1 How it works

- **`main` = what's live, or ready to go live.** Nobody works on it
  directly; GitHub protects it: changes only through a pull request with
  one approval, no force-push, no deleting it. You're the admin, so you
  can bypass the rule (that's how `/release` still pushes its version
  commit) - use that for your own merges and releases, not as a habit.
- **Every task = one branch = one pull request.** Branch names say who
  and what: `augusto/12-calendario`, `nico/fix-filtro`.
- **Only you release and deploy.** His work reaches the live site when
  you merge it and run `/release` + section 7.2.
- **Split the work by GitHub issue** and assign it, so you don't both
  build the same thing: `gh issue edit 12 --add-assignee augustohechem`.

### 12.2 Review and merge his pull request

You'll get a GitHub notification ("review requested"). Then:

1. **Read it.** On GitHub: the pull request's **Files changed** tab. Or in
   **PowerShell**: `gh pr view 15` and `gh pr diff 15`. Check the
   checklist in the description is ticked - especially "no real data".
2. **Try it on your machine**, for anything beyond docs. **PowerShell:**
   ```powershell
   gh pr checkout 15                                      # your folder now has his branch
   python .claude/skills/smoke-test/smoke_test.py --all   # must pass
   python app.py                                          # look at it
   git switch main                                        # back to main when done
   ```
   Or in **Claude**: `Review PR #15` (it can run `/code-review` on it).
3. **Approve or ask for changes.** On GitHub: **Review changes** →
   *Approve*, or *Request changes* with comments. He fixes things by
   pushing more commits to the same branch; the PR updates by itself.
4. **Merge** with **Squash and merge** (one tidy commit per pull request
   on `main`). The branch is deleted automatically. **PowerShell:**
   `gh pr merge 15 --squash`.
5. **Update your copy.** **PowerShell:**
   ```powershell
   git switch main
   git pull
   git branch -D practica-augusto       # only if you used "gh pr checkout"; -D because a squash merge looks unmerged locally
   ```

The first time (PR #15, his practice file) went exactly like this.

### 12.3 Your own work alongside his

Same cycle: branch → commits → `gh pr create --fill` → merge (section 6).
Merge pull requests one at a time; after each merge, the other open
branches bring `main` in (`git pull origin main` on that branch), so
conflicts get fixed on the branch, never on `main`.

### 12.4 When two changes collide

- **Conflict in a pull request** (GitHub says "This branch has
  conflicts"): whoever owns the branch runs `git pull origin main` on it,
  fixes the marked lines, commits, and pushes. `CONTRIBUTING.md` has the
  step by step; Claude can help ("help me resolve this merge conflict").
- **Two database migrations in flight:** both branches may have picked
  the same number (say `m008_`). Agree the order before merging; the one
  merged later is renamed to the next number (`m009_`). The release
  check refuses two files with one number. Each must still pass on its own.
- **Version / CHANGELOG:** never on a branch - `/release` writes them on
  `main`, so they can't conflict.


---

*Keep this file in step with reality: when a procedure changes (a new
migration, a new command), update it in the same change. Claude's
`/release` checks it for drift.*
