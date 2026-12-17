# Changelog

Notable changes to this project, newest first. This is a hobby project
(not a published package), so version numbers are informal — mainly a
way to answer "what's actually live right now, and what changed since
last time?" now that deploying is a manual `git pull` + Reload step on
PythonAnywhere, not automatic. For the *reasoning* behind any specific
decision below, see `CLAUDE.md` — this file just says what happened
and when.

## Next Features (ideas, not yet built)
The wishlist that used to live here moved to **GitHub Issues**
(https://github.com/nlopezk/asados/issues, 22 Oct 2026), so it has one
home instead of two copies drifting apart. Add new ideas there, not
here; this file records what SHIPPED. "One role per user per asado"
wasn't carried over: it was already built (`new_asado()`/`edit_asado()`
refuse a repeated participant).


## [3.4.0] - 2026-12-17
> **Includes a migration: `migrate_add_perfil_ajustes.py`.** On the
> server, run it with the others, right after `migrate_add_backoffice.py`,
> **before** clicking Reload: the new profile page reads its levels and
> badges from the tables it adds, so without it every profile fails. It
> runs on `accounts.db`, backs it up first, and adds two tables filled
> with today's levels and badges. If 3.3.0 was never deployed, this
> deploy covers both: run every migration in the list.

### Added
- **Brasa Wrapped** (#39): the June and December summary of the group's
  asados, as full-screen cards, with a shareable "Boleta" image. Open for
  30 days around the end of each semester (the December one from 24 Dec);
  a banner on the home page announces it.
- **Resumen's ranking** (#25): the leader in a card of their own, the
  positions with medals and how far each person is from the next, who
  went up or down since the last asado, and "Ver la temporada", a replay
  of the season month by month. The full table is still there, folded.
- **Resumen's headline tiles** (#1): asados, total and average points,
  favourite cocción and day, days since the last asado, and the longest
  streak, for the whole group or one person.
- **Perfil** (#34): each person's own page, from their name in the menu.
  Points, level on "El camino del fuego", position, 12 badges with their
  story, a timeline, and who they share the grill with most. "Perfil
  público" shows it as the group sees it.
- **"?" on the profile**: one beside the level explains how you go up
  (and roughly how many asados each level takes), one beside "Insignias"
  explains how every badge is earned.
- **Backoffice → Perfil**: staff can rename levels and change where they
  start, and change each badge's name, goal, medal and icon, retire one
  or add a new one. Levels and badges are worked out on every visit, so
  a change applies to everyone at once; nobody's points change.

### Changed
- **Ties share a place everywhere** (1, 2, 2, 4): Resumen, the Wrapped
  and the profile all agree on who's where.
- **The brand guide** now separates rules from examples (committee's OK).
- Old profile links (`/usuario/...`) open the new profile.

## [3.3.0] - 2026-12-17
> **Includes a migration: `migrate_add_backoffice.py`.** On the server,
> run it with the others **before** clicking Reload: the new code reads
> the points weights from the tables it adds, so without it every page
> fails. It runs on `accounts.db` (not the group files), backs it up
> first, adds one column and two tables filled with today's weights,
> and changes nothing that exists. Then let yourself in with
> `python3 manage_groups.py staff <your-username> on`.

### Added
- **Backoffice (part 1)**, for staff only, at `/backoffice`. Staff can
  change the weight of any option in the points formula (Tipo de Carne,
  Cocción, Superficie, Local, Rol), add a new option, or retire one.
  Every change shows before and after, asks for confirmation, applies
  to every group at once, and is recorded in the backoffice's Registro.
  The formula itself is not editable.
- **Staff accounts**, switched on from the terminal
  (`manage_groups.py staff <user> on|off`, or `staff-create` for a
  backoffice-only login). Staff in a group see a link on Config; for
  everyone else the backoffice doesn't exist.

### Changed
- **The points weights moved out of `config.py` into the database.**
  Nothing changes for anyone's points: past asados keep exactly the
  points they were saved with, and the starting weights are today's.
  A new weight counts from the next save of an asado.
- **Retired options** no longer appear when adding an asado. Old
  asados that used one keep it, marked "(retirado)", and can still be
  edited.


## [3.2.0] - 2026-12-17
> **No migration in this release.** Deploy as usual: backup, `git pull`,
> run the migrations (each one just says it's already applied), Reload.

### Added
- **Calculadora de Asado (#7).** Tell it how many men, women and
  children are coming, plated lunch or picoteo, charcoal or gas, and
  which meats, and it says how much to buy: kilos of meat split by
  type, plus charcoal, bread, drinks, salads and salt. A result is a
  link you can send to the group. It saves nothing and never touches
  the points. Its numbers come from Corrales del Sur's public
  calculator for now, and can be replaced with the group's own.
- **Herramientas**, a new menu item: a page with the group's tools,
  today the Calculadora.
- **Your name in the menu is now a link to your own profile.**

### Changed
- **The menu is shorter**: "Base de Asados" now reads "Base" (the page
  keeps its full name), and **Ubicaciones moved into Config**, as a
  card under Mi Perfil. With Herramientas added, the menu still fits in
  one row on any screen 1203px wide or more, including 1280px and
  1366px laptops.
- The home page's Calculadora button is gone; the calculator lives
  under Herramientas.


## [3.1.0] - 2026-11-28
> **Includes a migration: `migrate_add_fotos.py`.** On the server, run
> it with the others **before** clicking Reload: the new code needs the
> table it adds. It only creates a new, empty table; nothing that exists
> changes. **Photos also need a `cloudinary.txt` on the server**
> (WORKFLOW.md 8.6); without it the site works as before, just without
> photos.

### Added
- **Fotos (#28).** Every asado can have a gallery of up to 30 photos.
  Add them while creating the asado, or later from its page. On a
  phone, "Tomar foto" opens the camera directly and "Elegir fotos" lets
  you pick several from the gallery.
- **The asado's page shows its photos** in a grid. Tap one to see it
  full screen, swipe (or use the arrows) to go through them.
- **The home page cards show each asado's first photo** and how many it
  has: on the right on a computer, as a strip under the title on a
  phone. They load as you scroll, so the page stays quick.
- **Photos are shrunk on your phone before uploading**: faster on
  mobile data, and the phone's hidden GPS location is removed, so a
  photo taken at someone's house doesn't reveal where it is.
- **Anyone can add photos; whoever added a photo, or an admin, can
  delete it.** Actividad shows who added or removed photos.


## [3.0.0] - 2026-11-28
**The app is now Brasa.** A new name and a whole new look, following the
brand guide the committee approved (`docs/brand/BRAND.md`). Nothing about
your data, points or standings changes, and there are no database
changes in this release: the migrations all report "already present".
After the update, refresh once with Ctrl+Shift+R (or pull down on the
phone) if the page still looks dark.

### Added
- **The Brasa brand guide** in the repo: colours, fonts, logo rules and
  the logo files themselves (#22).

### Changed
- **New name: Brasa.** Browser tabs say "Resumen – Brasa", the login
  page shows the full Brasa logo, and the footer reads "Brasa · v3.0.0".
  An asado is still an asado: "Añadir Asado", "Base de Asados" and the
  rest keep their names. The web address stays the same (#23).
- **A light look.** Cream pages and cards, dark brown text, burgundy
  titles and links, and the green "Añadir Asado" as before. New fonts:
  Besley for titles and numbers, Libre Franklin for everything else.
  Built to be readable outdoors, at the grill.
- **The header** is burgundy with the Brasa "B" and your group's name;
  the page you're on is marked in a light leather colour. Same links,
  same ☰ menu on phones.
- **New browser-tab icon:** the Brasa "B".
- **Everyone has a new colour** (the dot next to your name and your line
  in the Resumen chart). The old colours were made for the dark
  background and several were hard to see on the light one.
- **The cow** in the asado form is burgundy now, and the cuts you pick
  light up in leather.
- **Messages** (saved, error) always show an icon; errors are burgundy
  instead of red.
- **Stat numbers on profiles** are bigger and bolder.


## [2.2.1] - 2026-11-14
No database changes in this release: the migrations all report "already
present".

### Changed
- **The calendar folds away.** It still opens on every visit, but an
  "Ocultar" button next to its title (or the title itself) folds it, so
  the asado list comes up sooner; "Mostrar" opens it again.
- **Month and year have their own arrows:** "‹ Noviembre ›  ‹ 2026 ›".
  The year arrows jump to the same month a year back or ahead.
- **Who was there, at a glance:** each asado in the calendar shows a
  small dot per participant, in their usual colour (the same as in
  "Resumen del Grupo" just above), before its name. Dots and name
  together take at most two lines.
- **Every day in the calendar is the same size.** A day with more
  asados than fit scrolls inside its square instead of stretching the
  whole week, and a "3 asados" note beside the day number says there's
  more.


## [2.2.0] - 2026-11-14
> **Includes a migration: `migrate_add_asado_status.py`.** On the
> server, run it with the others (README, "Deploying an update", step
> 3) **before** clicking Reload: the new code needs the column it adds,
> and every page with asados would show an error until it's there. It
> marks every asado dated today or earlier as confirmed, so **nobody's
> points change**, and prints how many future-dated ones it marked as
> planned (expected: 0).

### Added
- **A calendar on the home page** (#5), between "Resumen del Grupo" and
  the list: the month's asados on their days (weeks start on Monday),
  arrows to change month and a "Hoy" button to come back. Click an
  asado to open it; the "+" on any day opens a new asado with that date
  already filled in. On a phone it's a list of the month's asados.
  Changing month keeps the list's filters, and filtering keeps the month.
- **Planned asados** (#17). An asado can now be added ahead of time:
  dated in the future it's *Planificado*, shown with a dashed border and
  its label, and it earns no points and appears in no standings, totals
  or charts (nor in the CSV export). Once its date has come it shows
  *Por confirmar*: the home page lists it at the top, and its page has a
  **Confirmar asado** button. Confirming opens the usual form, so you can
  fix who actually came and what was cooked; saving it works out the
  points, and they count from then on. Any save on or after the date
  confirms it, and moving a confirmed asado to a future date makes it
  planned again. The asado form's button says what saving will do
  (Añadir / Planificar / Confirmar), and its points preview is marked
  as an estimate for a future date. Actividad shows "X confirmó el
  asado", and Base de Asados has a new Estado column.

### Fixed
- **On phones, each participant's Rol was printed on top of their
  points** on the home page's asado cards ("Asador" over "1.0 pts"),
  since 2.1.0. The Rol now has its own column on a phone.

### Added (for development, not visible on the site)
- `GLOSSARY.md` (what *Planificado*, *Por confirmar*, *Confirmado* and
  *Confirmar* mean) and `docs/adr/0001-...`, the first recorded design
  decision: why planned asados only count once a member confirms them.
- Smoke-test checks for both features (now 325), including every points
  total before and after adding a planned asado. `--real-copy` now runs
  the deploy migrations on its copies first.
- `CONTRIBUTING.md`, a pull-request template and `.gitattributes`, for
  working on the app with a second person through branches and pull
  requests (WORKFLOW.md section 12 is the owner's side).


## [2.1.0] - 2026-10-22
No database changes in this release: the migrations all report "already
present".

### Fixed
- **Security: a display name could run code in other people's
  browsers.** The asado form's live points preview inserted each
  participant's name as HTML, and anyone can set their own name on
  Configuración, so a name containing a script ran for whoever opened
  the form next (a "stored XSS"). Names are now always shown as plain
  text. The smoke test checks this in a real browser.
- **On phones, the Resumen chart's toolbar covered the "1a" and "Todo"
  buttons.** The toolbar is hidden on narrow screens (pinch to zoom,
  double-tap to reset).
- **The server now checks a submitted asado itself**, instead of
  trusting the browser: a missing name or date, no Tipo de Carne, or a
  category the app doesn't know now gets a clear message. Before, an
  asado with no Tipo de Carne was saved and scored as weight 1, and a
  missing field showed a bare error page. Existing asados are all
  valid under the new rules (checked first).
- "Gas **on** Kanka" on the home cards now reads "Gas **en** Kanka",
  and the double dot before each participant's name is gone.

### Changed
- **A new look, same colours.** The app now uses one consistent set of
  thin line icons instead of emoji (the meat-type emoji stay), a flame
  logo that is also the browser-tab icon, and fewer sizes, frames and
  shadows overall. Each browser tab shows the page's name.
- **A calmer navigation bar:** plain links with icons instead of nine
  boxes, a brass underline under the page you're on, "Añadir Asado" as
  the one green button, and your name with "Salir" grouped at the end.
- **The login page** is a centred card with the logo and the Indio
  quote.
- **Home:** "Añadir Asado" sits next to the "Listado de Asados"
  heading; each card shows its date top right, the details with small
  icons instead of "|" separators, and the participants in aligned
  columns (name, rol, points).
- **Resumen:** "Puntos Totales" is now the third column, so it's
  visible on a phone without scrolling sideways; the filters, table and
  chart line up at one width; the sorted column is no longer a solid
  red block.
- **Actividad** is one panel with a divided list instead of a separate
  box per entry.
- **Forms:** labels in normal sentence case instead of ALL CAPS;
  buttons as wide as their label on a computer (full width on phones);
  light dashed "+ Añadir otro…" buttons; the weights shown as small
  "peso 1" tags, with "mayor" marking the Tipo de Carne that counts.
- **Easier to read and to tap:** links are a lighter brick red (the old
  one was too faint on the brown cards, especially outdoors); on phones
  every button and link is at least a fingertip in size, iPhones no
  longer zoom in when you tap a filter, and each participant row on
  the form takes two lines instead of four.
- **Screen readers:** every page has a proper title heading, and the
  form's repeated dropdowns and icon-only buttons have spoken names.

### Added (for development, not visible on the site)
- `asado_record.py`: the one place an asado is saved, edited and
  deleted, used by the web pages and the seed script alike (it was
  written out three times before, and the copies had drifted). Tested
  directly in the smoke test. Changing it doesn't change any stored
  data: the same 18 saves through old and new code gave identical
  results.
- `WORKFLOW.md`: a step-by-step guide to working on the app, with every
  command, including what to do when something goes wrong.
- The `ui-review` skill (`/ui-review`), and new smoke-test checks: the
  asado module without the website, and the display-name XSS guard in
  a real browser.


## [2.0.1] - 2026-10-22
> **Includes a migration: `migrate_locations_unique_name.py`.** On the
> server, run it with the others (README, "Deploying an update", step
> 3) **before** clicking Reload. On the original group it only says
> "already present"; it does its work on groups created since 2.0.

### Fixed
- **The navbar wrapped onto two rows on many laptop-sized screens.**
  The one-row/☰ switch point (1168px) had been measured while logged
  in with a 4-letter name, and the username sits in the same row, so
  for anyone with a longer name the links wrapped between 1169px and
  up to 1242px. The name in the navbar is now capped (a long one ends
  in "…", the full name shows on hover and in full in the phone menu),
  and the switch point was re-measured for the longest possible name
  plus a small safety margin: 1250px.
- **Configuración scrolled sideways on small phones.** The user list
  table asked for 160% of the screen width (a style meant for
  two-column tables was applied to its four header cells). It now
  sizes columns to their content and, on a very narrow screen, scrolls
  inside its own box instead of the whole page. The same style fix
  applies to the Participantes table on an asado's page.
- **The home page's "Usuario" filter could push a phone screen
  sideways** when someone's name was long. The dropdown now shrinks to
  fit.
- **New groups were missing a safety net on saved-location names.**
  The database is meant to refuse two saved locations with the same
  name (the app already checks, this is the backstop behind it). The
  original group has it, but `schema.sql` never got it, so every group
  created since 2.0 didn't. `schema.sql` now has it, and
  `migrate_locations_unique_name.py` adds it to existing groups without
  moving any data (it stops and lists them if a group already has two
  same-named locations, rather than guessing which to rename).

### Added (for development, not visible on the site)
- **Project skills for Claude Code** in `.claude/skills/`:
  `smoke-test` (one reusable check of the whole app - about 80
  functional checks on throwaway data, every page against a read-only
  copy of the real data, and a phone-to-desktop layout sweep in a real
  browser; it found all four bugs above), `new-migration` (procedure,
  template and a `compare_schema.py` that reports any difference
  between a database and `schema.sql`), and `release` (this checklist).


## [2.0.0] - 2026-10-18
### Added
- **Groups: one site, several separate competitions.** Each group gets
  its own database file (`groups/<slug>.db`) with its own members,
  asados, points, locations and activity log. Everyone logs in on the
  same page and only ever sees their own group — not because queries
  filter by group, but because each request can only open its group's
  file, so there is no filter to forget. The existing data became the
  group **"Parrilla y Alma"**, with every id unchanged.
- **`accounts.db`**: logins, the list of groups, and memberships. A
  password now belongs to the login; display name and role belong to
  the group (an admin of one group has no powers in another). The
  tables already allow one login in several groups — for now the code
  keeps it to one, so lifting that later needs no migration.
- **`manage_groups.py`** (`create` / `list` / `rename`): the site
  owner's tool for groups. `create` makes the group's database and its
  first admin, and refuses to touch a file that already exists.
- **`migrate_to_groups.py`**: the one-time conversion. Copies
  `asados.db` (never modifies it — that's the rollback plan), moves
  logins into `accounts.db` in one transaction across both files, and
  prints row counts to prove nothing was lost. `--verify` checks that
  nothing was written to the old file between the migration and the
  Reload.
- The footer shows which group you're in.
- Each group has its own export token for the Google Sheets / Looker
  Studio link. The existing token was carried over, so the current
  Sheets formula keeps working unchanged.

### Changed
- **Everyone has to log in once after upgrading** (old login cookies
  aren't recognised). Passwords are unchanged.
- **Usernames are unique across the whole site**, case-insensitively.
- `create_user.py`, `seed_random_asados.py` take a group slug first.
  `seed_random_asados.py` no longer has a default target at all — it
  used to write random asados into the real database if you forgot.
- The schema migrations and `backup_db.py` now run on **every** group
  (plus `accounts.db`, for backups). Backups go to
  `backups/<group-slug>/` and `backups/accounts/`.
- The app refuses to open a database file that doesn't exist, instead
  of silently creating an empty one (which, with one file per group,
  would have meant asados quietly saved into a stray empty "group").

### Removed
- **`init_db()`.** It ran `schema.sql`, `DROP TABLE` included, against
  whatever database the app was using. `manage_groups.py create`
  replaces it for new groups, and can't be aimed at existing data.
- `export_token.txt` is no longer read (its value now lives in
  `accounts.db`).

### Fixed
- **Open redirect on login.** `/login?next=https://elsewhere` used to
  log you in for real and then send you to any website — a convincing
  phishing setup. `next` now only ever goes to a page on this site.


## [1.7.4] - 2026-09-17
### Fixed
- **Adding one asado could create two.** A user double-tapped submit on
  a phone and got two identical asados a second apart. Nothing in the
  form stopped a second submission, and `/asado/new` turned out to be
  the ONLY POST route without a natural backstop (a duplicate user or
  location is rejected by a constraint; an edit is idempotent; a delete
  no-ops). Fixed in two layers: the submit button disables itself, and
  a one-shot per-form token makes the server refuse a replayed POST
  even with JavaScript off. The button guard deliberately checks
  whether an earlier handler cancelled the submit first — disabling it
  on a cancelled submission would have left the form permanently
  unsubmittable.
- **Backups could silently overwrite each other.** Filenames are
  second-resolution, so two backups in the same second collided —
  measured: five in a row all wrote to one file. They now get a `-2`,
  `-3` suffix when a name is taken.
- **`locations.address` / `latitude` / `longitude` were not actually
  `NOT NULL`** in the real database, despite `schema.sql` declaring
  them so and the docs describing that as the last-resort backstop.
  The table predates those constraints and no migration ever applied
  them. No bad data had slipped through. `migrate_fix_schema_drift.py`
  applies them, and refuses to run if any offending row exists.
- **Three foreign keys had no index** — `activity_log.asado_id`,
  `activity_log.user_id`, `locations.created_by`. Same migration adds
  them; `schema.sql` now has them too, so fresh databases match.
- **The session cookie was missing the `Secure` flag** on a public
  HTTPS site. Now set when the environment shows PythonAnywhere or
  `ASADOS_HTTPS`, and deliberately left off otherwise so local
  development over plain HTTP can't lock itself out.

### Changed
- **The home page went from 68 queries to 10.** Participants and Tipo
  de Carne are fetched for the whole page in two queries instead of
  two per asado. This is the page you land on right after saving, so
  its latency is exactly what reads as "did that work?" — which is
  what prompts a second tap. Verified to return byte-identical data on
  every filter combination, including the empty result.
- `check_cow_svg.py` reports hidden (`display:none`) shapes, and fails
  if a hidden one is a real cut.
- `config beta.py` is gitignored — untracked was never the same as
  safe from `git add .`.
- **Docs: seven stale claims corrected**, all found by the audit.
  CLAUDE.md still said "Currently at v1.0.0", described the live site
  as an empty test database awaiting real data, called the cow diagram
  a planned follow-up, claimed `__pycache__` files were committed, and
  said the project has no charting library (Plotly runs on two pages).
  Asado counts are now described as a snapshot to be counted, not
  quoted. README's file tree regained `user_profile.html`.

### Audited and found clean
All 23 routes correctly guarded; CSRF on every POST form; no XSS
surface; no SQL injection (6 payloads fired at the sort whitelist
changed nothing); no orphaned rows; `integrity_check` and
`foreign_key_check` both clean; all 269 participations' points match
their own frozen weights; `delete_asado()` covers every child table;
no secrets or data files tracked; VERSION/CHANGELOG/tag in agreement.
Every page also rendered with Jinja set to error on any undefined
variable — the five that tripped were all deliberate optional
prefills, not bugs.

## [1.7.3] - 2026-09-12
### Changed
- **The cow was redrawn, and it now has 31 clickable cuts** (was 28).
  The four that previously had no shape all got one: **Asado
  Carnicero, Entraña, Estomaguillo and Posta Negra**. **Palanca and
  Estomaguillo are now separate regions** where a single shape used to
  cover both, so clicking is no longer ambiguous between them. The
  torso is re-tiled over a new "meat mass" shape, and every region id
  was renamed (`lomo_vetado` -> `Lomo_Vetado`).
- **Coludas lost its region** in the redraw and is now the only
  dropdown-only cut. It is deliberately still selectable: cuts are
  stored by display name, so anything already recorded as "Coludas"
  keeps working.
- App-side this was three steps and no new code: re-point the slugs in
  `config.py`, run `check_cow_svg.py`, run `build_cow_partial.py`.

### Fixed
- **`build_cow_partial.py` would have resurrected hidden shapes.** It
  strips the drawing's inline styles so CSS can own the colours, and
  `display:none` lives in that same attribute — so a path hidden in
  Inkscape came through VISIBLE. The new drawing carried two hidden
  leftovers that would have appeared as blobs on the cow. Hidden paths
  are now skipped and reported.
- **A shape whose layer offset sat on the path instead of its group
  lost that offset**, rendering far away from the rest of the cow. The
  same file can legitimately use both forms; the two are now composed
  together.
- `check_cow_svg.py` reports hidden shapes, and **fails** if a hidden
  one is a real cut — the "I hid a region by accident" case.

## [1.7.2] - 2026-08-27
### Changed
- **The Cortes list is alphabetical** in both the picker and the
  `/cortes` reference page. `config.py` still stores the cuts
  anatomically (front to back, with butcher's-chart section comments)
  because that's what makes it checkable against the drawing — the
  sort happens at display time. Accents are stripped for the
  comparison so "Entraña" files under E rather than after Z.
- **The meat icons moved inside the frame, beside the cow.** They were
  a sibling of the cow's box, which left them floating outside it,
  looking like they belonged to whatever came next in the form. Now
  the cow and the icons share one bordered card, with the cut dropdown
  and chips below a divider inside it. On a phone the icons wrap under
  the cow rather than squeezing it.
- **Detail pages have a "← Volver" link, top right** — on an asado and
  on a user profile. The navbar's "Inicio" reads as global navigation;
  on a page you clicked into, "take me back" belongs next to what you
  were looking at. The old bottom-of-page "Volver al listado" link on
  the asado page was removed: three ways home on one page is noise.

## [1.7.1] - 2026-08-27
### Added
- **Malaya now has a region on the cow** — 28 clickable cuts, up from
  27. It was the one well-used cut without a shape (on four of the
  five reference charts, and the group's 5th most-used cut name). Its
  seven neighbours were reshaped to make room, since the torso was
  already fully tiled; all seven re-verified.
- Only four cuts remain dropdown-only, and two of those can never be
  drawn on a side view: Asado Carnicero and Entraña are internal cuts.

## [1.7.0] - 2026-08-27
### Added
- **The cow.** Selecting "Corte de Vacuno" now shows a hand-drawn
  Chilean despiece diagram with **27 clickable regions**. Hover (or
  tap) a cut to see its name; click to add it, click again to remove
  it. The dropdown and the drawing are two views of one selection —
  picking a cut either way highlights the region and adds the chip.
- The drawing ships as source (`vaca_svg.svg`, drawn in Inkscape) plus
  a build step (`build_cow_partial.py`) that generates the inlined
  partial: it converts ids to `data-corte`, strips the inline fills so
  CSS can control hover/selection, drops the mm dimensions, and rounds
  coordinates to 3 decimals (~20% smaller). **Edit the .svg and re-run
  the script; never edit the generated file.**
- The same diagram appears on `/cortes` in read-only mode, where
  tapping a region just names and highlights it.

### Changed
- **Cut list is now 32, reconciled against the drawing** (was 27).
  Four cuts the drawing has that the list didn't: **Charchas, Cogote,
  Coludas, Lagarto de Mano**. Osobuco split into **de Mano** and **de
  Pierna**, matching the reference chart. Slugs now match the SVG's
  own element ids verbatim, so the artwork can be re-exported without
  a renaming step.
- Five cuts have no region and stay dropdown-only: Asado Carnicero and
  Entraña are internal cuts that can't appear on a side view; Malaya,
  Posta Negra and Estomaguillo simply aren't on the chart the drawing
  came from. **Malaya is worth adding later** — it's on four of the
  five reference charts and is the group's 5th most-used cut name.

## [1.6.1] - 2026-08-27
### Changed
- **Cut list reconciled against five real Chilean despiece charts and
  the group's own 239 asado titles** — 21 cuts to 27. The first pass
  had missed six that are both drawn on the charts and actually used
  here: **Ganso** (12 mentions, a distinct cut from Punta de Ganso's
  9), **Posta Paleta**, **Pollo Barriga**, **Estomaguillo**, **Pollo
  Ganso** and **Asado Carnicero**. **Entraña** had been marked as
  having no place on the diagram, which was simply wrong — it's drawn
  on the charts and used twice by the group. The list is now ordered
  anatomically (front to back) rather than arbitrarily, so the
  dropdown reads in the same order your eye crosses a butcher's chart.

### Added
- `check_cow_svg.py` — checks a hand-drawn cow diagram against the cut
  list before it's wired in: every cut has exactly one shape, no
  duplicate names, a viewBox is present, no embedded bitmap. Each of
  those fails *silently* once it's in the app, so catching them up
  front is the point.

## [1.6.0] - 2026-08-27
### Added
- **Cortes de vacuno**: when an asado's Tipo de Carne is "Corte de
  Vacuno", a sub-picker appears to record which individual cuts were
  on the grill (Lomo Vetado, Punta de Ganso, Malaya, ... — 21 Chilean
  cuts to start, easy to extend in `config.py`). Selected cuts show as
  removable chips, are saved with the asado, appear on its detail page,
  and are recorded in the activity log when an edit changes them.
  **They are descriptive only and do not affect points at all.**
- **Small icons for the other meat types** — 🐑 🐖 🥩 🍖 🍗 🌭 🍔 🐟,
  each with its label, shown beside the cut picker when both apply.
- **`/cortes`** — a reference page listing every cut and the icon
  legend. Linked from the cut picker and from an asado's Cortes row,
  deliberately not from the navbar.
- **`asado_cortes` table** + `migrate_add_cortes.py`.

### Changed
- **First schema change this project ships WITHOUT wiping the
  database.** Previously the only way to change the schema was
  `init_db()`, which drops every table — fine with seeded test data,
  catastrophic now that the database holds the group's real history.
  Schema changes now ship as additive, idempotent migration scripts
  that back up first and print before/after row counts;
  `migrate_add_cortes.py` is the pattern to copy. `schema.sql` is now
  documented as being for fresh databases only, and CLAUDE.md's old
  "any schema change requires recreating the DB" advice — which would
  now destroy 239 asados — has been rewritten.
- "New Asado" heading is now "Añadir Asado" — it had been sitting in
  English since Phase 1, against the app's Spanish UI convention.

## [1.5.0] - 2026-08-27
### Changed
- **Home page reordered**: "Resumen del Grupo" is now the first thing
  on the page (its title is a real `<h2>`, matching "Listado de
  Asados"'s size — bigger and clearer than the small `<h3>` it used to
  be), followed by "Listado de Asados", a new green "➕ Añadir Asado"
  shortcut button (same fill as the navbar's own Añadir Asado link),
  the filter form, then the asado list and pagination — unchanged
  internally, just moved.
- **Profile page chart replaced**: the personal cumulative-points
  step-line is now a bar chart of asados attended per calendar month
  (including months with zero, from this user's earliest participation
  through the current month) — one flat bar color per user, rounded
  top corners, no legend/modebar/zoom chrome. See
  `build_user_monthly_chart_data()` in app.py and CLAUDE.md's "User
  profiles" section for the full reasoning (count vs. points, why every
  month is filled in, why one flat color).

## [1.4.0] - 2026-08-20
### Added
- **User profiles** (`/usuario/<id>`): click any name + color dot —
  in Resumen's table, the home page's participant lists, or the new
  "Resumen del Grupo" cards below — to reach that person's own page:
  Puntos Totales, Participaciones, Promedio, Posición, a personal
  cumulative-points chart, and their full asado history.
- **"Resumen del Grupo"**: a friendly, all-time summary strip at the
  top of the home page — one compact card per participant (color dot,
  name, total points, participation count), sorted the same way
  Resumen defaults to. Deliberately less detail than Resumen's own
  table and independent of the home page's own filters — a stable
  "who's in this group" snapshot, not a second standings table.
- **"Inicio" nav link**, between Añadir Asado and Resumen — the 🔥
  Asados logo always linked home too, but wasn't always obvious as a
  clickable nav item. The navbar's collapse breakpoint moved from
  1125px to 1168px to fit the 8th link — re-measured in a real browser
  the same way every previous addition was, not guessed.

## [1.3.0] - 2026-08-20
### Fixed
- **Typing a comma into a decimal field (Peso Total, or Ubicaciones'
  Latitud/Longitud) silently produced the WRONG NUMBER, not an error.**
  `<input type="number">` only ever accepts '.' as a decimal separator
  per the HTML spec — typing "2,5" doesn't get rejected, the comma
  keystroke is just dropped, leaving "25" in the field (ten times too
  large) and the browser reports it as valid. Confirmed by actually
  typing it into a real browser. Since this app's users are Spanish/
  Latin-American, where ',' is the everyday decimal separator, this was
  a genuine, silent data-corruption risk, not a cosmetic inconvenience.
  Fixed at both layers: the affected inputs are now `type="text"
  inputmode="decimal"` with a live comma-to-period normalizer, and a
  new `parse_decimal()` in `app.py` accepts either separator
  server-side regardless of what actually reaches it. `Cantidad de
  personas` (a headcount, never a decimal) was left as `type="number"`
  — nothing to fix there.
### Added
- **The same user can no longer be added twice to one asado's
  participant list** (e.g. as both Asador and Comensal). Prevented at
  the UI level (an already-picked user is disabled in every other
  row's dropdown) and enforced server-side regardless — both
  `new_asado()` and `edit_asado()` reject the whole submission before
  writing anything if a duplicate slips through.

## [1.2.1] - 2026-08-20
### Fixed
- **1.2.0's color dots were invisible after deploying**, for anyone
  who'd already visited the site before the update — a real browser
  caching gap, not a server bug (confirmed: the live `style.css` had
  the correct new CSS the whole time). `base.html`'s stylesheet link
  had no cache-busting, so a browser that already had an old
  `style.css` cached had no reason to fetch the new one — the `<span>`
  dots rendered in the HTML same as always, just with no CSS around to
  make them visible. Now links as `style.css?v={{ version }}`, so
  every version bump forces a fresh fetch automatically — nothing
  extra to remember on future releases. A hard refresh
  (Ctrl/Cmd+Shift+R) already fixed it for anyone hitting this before
  pulling this release.

## [1.2.0] - 2026-08-20
### Added
- **Resumen chart**: a Plotly line graph below the standings table,
  one step-line per user showing their cumulative points over their
  whole history — pannable (drag, or the mini-overview strip), zoomable
  (scroll/pinch, or box-zoom), and filterable by period (3m/6m/1a/Todo
  preset buttons), all built into Plotly's own date axis. Deliberately
  independent of the table's Año/Semestre filters — the chart always
  shows full history, with its own interactive range as the way to
  focus on a period. Colors are the `dataviz` skill's own validated
  categorical palette, checked against this app's actual walnut card
  surface, not eyeballed — see `CLAUDE.md`'s "Resumen's chart" section
  for the full reasoning.
- **The same per-user color now shows up everywhere**, not just the
  chart: a small dot next to each name in Resumen's table, and next to
  every participant on the home page's asado cards. One shared
  function (`get_user_color()`) decides it, exposed to every template
  as `user_color()` — see CLAUDE.md's "One color per user, everywhere"
  section.
### Fixed
- The chart's legend genuinely overlapped the rangeslider beneath it
  at every screen width (a real ~14px DOM overlap, not just a
  narrow-screen issue) — moved to sit above the plot instead, where
  nothing else competes for the same space, and re-verified across an
  18-point width sweep from 320px to 1600px rather than the 2–3 sample
  breakpoints the first pass shipped with. See CLAUDE.md for what
  actually broke (twice) and why a narrow spot-check missed it.

## [1.1.0] - 2026-08-20
### Added
- **Looker Studio / Google Sheets export** (`/export/base-asados.csv`):
  the same data as the existing "Exportar CSV" button, but reachable
  without logging in — gated by a long random token in the URL instead
  (`export_token.txt`, auto-generated on first run, gitignored exactly
  like `secret_key.txt`). Meant to be fetched by a Google Sheet's
  `=IMPORTDATA(...)`, which then Looker Studio reads via its ordinary,
  built-in Sheets connector — no SQLite connector exists for Looker
  Studio, so this is the bridge. See `CLAUDE.md` for the full setup
  steps and the reasoning behind the token-over-login design.
- Both CSV routes (the existing login-gated one and the new token-gated
  one) now share one response-building function, so there is exactly
  one place that decides what "the CSV export" contains.

## [1.0.1] - 2026-08-19
Data correction release — no application code changed, only the
historical data, `.gitignore`, and the docs.

### Fixed
- **Gas asados were scored slightly low across the whole history.** The
  original spreadsheet had Gas cocción at weight 0.5, while `config.py`
  has always said 0.7. `Base Histórica v2.csv` corrects it at source,
  and re-importing brought 98 rows (every Gas asado) into line — both
  the stored points and the frozen `coccion_weight` column, so Base de
  Asados can't show a weight that doesn't produce the points beside it.
  Group total went 199.75 → 208.25; the standings order is unchanged.
- **`.gitignore` now uses the glob `Base Histórica*.csv`.** The 1.0.0
  rule named one exact filename, so `Base Histórica v2.csv` showed up
  untracked but un-ignored — the same near-miss the 1.0.0 audit had
  just caught with v1, on a public repo holding real home addresses.

### Added
- Two new asados (14 and 15 Aug 2026, both Nico G.), bringing the
  history to **234 asados / 264 participations**.

## [1.0.0] - 2026-08-14 — "Primera versión completa"
First version with the group's **real history** in it (232 asados,
262 participations, imported from the historical spreadsheet) rather
than test data, and the first full audit pass over the whole codebase.
Phases 1, 2, 3, 5 and 6 of the roadmap are done, and Phase 4's
leaderboard half shipped here as "Resumen".

### Added
- **Historical data import**: the group's real asado history (Jan–Aug
  2026) replaced the ~149 randomly-generated test asados. Points and
  weights were imported EXACTLY as originally calculated in the
  spreadsheet rather than recalculated, so past scores are untouched by
  any later weight change — the same "frozen" rule the app already
  follows. Total points reconciled exactly against the source.
- **9 recurring locations** seeded into Ubicaciones from the imported
  history (the addresses that came up 4+ times), so the places the
  group actually uses are one dropdown pick away.
- Database **indexes** on every foreign key (`participations.asado_id`,
  `participations.user_id`, `asado_tipo_carne.asado_id`,
  `activity_log_changes.log_id`). SQLite indexes primary keys and
  UNIQUE columns automatically but never foreign keys, so these lookups
  were full table scans — invisible at today's size, but the home page
  runs two of them per asado shown.
- Explicit `SameSite=Lax` / `HttpOnly` on the session cookie — mostly
  making the existing browser-default behavior explicit, as a second
  layer behind the CSRF token check.

### Fixed
- **`/api/points` required no login** — the only endpoint in the app
  reachable without an account. It reads and writes nothing, so no data
  was exposed, but it did let an anonymous caller probe the scoring
  weights. Now `@login_required` like every other route.
- **Base de Asados showed two columns under the wrong headers**:
  "Cantidad Carne (kg)" was displaying the Rol weight (0.7/0.8/1.0) and
  "Peso Rol" was displaying kilograms of meat. An HTML table ties cells
  to headers by ORDER only, so reordering the headers without reordering
  the cells silently mislabels data. (The CSV export was unaffected —
  it keeps its own separate, still-correct column list.)
- The navbar now highlights whichever section you're currently in
  (a gold underline, same trim color as the navbar's own bottom
  border) — in both the desktop row and the phone dropdown.
- Base de Asados showed the literal word "None" in every empty
  Personas / Cantidad Carne / Lat. / Long. cell (those columns are
  genuinely optional). They render as blank cells now.

### Changed
- **README rewritten** — it still described the app as "Phase 3" and
  listed leaderboards and deployment as not-yet-built, both of which
  had shipped. Now documents every page, the deploy steps, and the
  three places a version number has to be bumped.
- `Base Histórica.csv` added to `.gitignore`. **This repo is public**
  and that file holds real home addresses and GPS coordinates for the
  whole group — the same reason `asados.db` was already ignored.
- `__pycache__/*.pyc` files finally untracked (`git rm --cached`).
  They'd been committed before `.gitignore` covered them, and gitignore
  never retroactively untracks files git already knows about.

### Fixed (also in this release)
- Resumen's standings table was flush against the left edge of its
  wide container instead of centered — a follow-on bug from capping
  its width narrower than the page, missing the `margin: 0 auto` that
  actually centers a width-capped block.
- Every navbar link (and `.secondary-button`/`.primary-button` links
  like "Exportar CSV") turned a hard-to-read brick-orange once clicked
  — the app's global `a:visited` rule was silently overriding those
  components' own white/text color, since `:visited` beats a plain
  class in CSS specificity. Fixed by having each component repeat its
  color under `:visited` too, rather than removing the global rule
  (which would have fallen back to the browser's own default purple
  visited-link color instead).

### Changed (also in this release)
- "Añadir Asado" is now a distinct muted green in the navbar — the one
  ACTION among otherwise purely navigational links.
- Navbar order is now: Añadir Asado, Resumen, Base de Asados,
  Ubicaciones, Config, username, Actividad, Salir.
- The navbar's collapse breakpoint moved from 1024px to 1125px,
  re-measured after adding the "🏆 Resumen" link (seven links need
  ~1151px, up from ~1026px). Left at 1024 it would have silently
  reintroduced the squeezed navbar between ~1125px and 1024px.

### Added — the Resumen page
- "Resumen" (`/resumen`): a standings/position table — one row per
  user, with their summed Tipo de Carne / Cocción / Superficie / Local
  / Rol weights, average points per participation, participation
  count, and total points. Sorted by total points by default; every
  column header is clickable to re-sort (click again to flip the
  direction), and sorting is a plain GET so a sorted view is a
  shareable URL. Filters by Año and Semestre (1° = ene–jun,
  2° = jul–dic, "Ambos" = no filter). No schema change — this reads
  the existing frozen weights/points.
  Note: the five "Suma" columns deliberately do NOT add up to Puntos
  Totales, and can't — the points formula multiplies those variables
  rather than adding them, so Superficie/Local/Rol scale the result
  instead of contributing a fixed share. They're there to show what
  KIND of asados someone has been at. This is stated on the page too.

## [0.11.1] - 2026-08-13
### Fixed
- Silenced 6 false-positive VSCode warnings in `_location_picker.html`
  caused by its embedded-JS checker misreading a Jinja `{% if %}`/
  `{% endif %}` pair inside a `<script>` block as broken JavaScript —
  purely cosmetic, never affected the running app. (A similar set of
  4 warnings remains in `_asado_form.html`'s `{{ weights|tojson }}`
  line — left as-is on purpose, since "fixing" it would mean adding
  real complexity to Flask's own recommended pattern for injecting
  server data into a `<script>` tag, just to quiet an editor-only
  false positive.)
### Changed
- The navigation bar collapses into a "☰" dropdown menu on screens
  narrower than 1025px, instead of wrapping its links into a multi-row
  clump. On a phone the navbar now takes 63px instead of 216px — it
  had been eating ~31% of the visible screen (~38% at 320px) before
  you scrolled at all. Desktop is untouched: above 1024px it's the
  same single row of links as always.
- Desktop pages use noticeably more of the screen's width — the main
  content area went from a flat 700px cap to 900px, and Base de
  Asados/Ubicaciones (the two spreadsheet-style pages) opt into an
  even wider 1500px cap. Mobile is untouched either way, since these
  are just upper caps.
- Base de Asados/Ubicaciones' tables now scroll VERTICALLY with the
  page itself, instead of inside their own small, separately-scrolling
  box. Horizontal scroll (for the widest tables) stays contained to
  the table itself, same as before. Trade-off: the column header no
  longer stays pinned in place while scrolling through a long table —
  CSS can't do both a page-scrolling table AND a sticky header AND
  horizontal scroll at once; that would need a JS-driven header.

## [0.11.0] - 2026-08-04
### Added
- "Registro de Actividad" (`/actividad`): a log of who created, edited,
  or deleted each asado, and when — visible to every logged-in user,
  not just admins. Edits show a field-by-field diff (old → new) for
  whatever actually changed; creates/deletes just show the action
  itself. New `activity_log`/`activity_log_changes` tables — requires
  re-running `init_db()` (wipes local data) before this version will run.
- "Ubicaciones Guardadas" (`/ubicaciones`): a reusable pool of saved
  locations. A new "💾 Guardar esta ubicación" checkbox on the asado
  form optionally adds whatever address/pin you just used to the pool
  (unchecked by default — a one-off, never-saved location still works
  exactly as before); a new "Ubicación guardada" dropdown then quick-
  fills from that pool next time instead of retyping an address or
  dropping a map pin. Any logged-in user can add/edit a saved location;
  deleting one is admin-only. New `locations` table — also requires
  re-running `init_db()`.
- `/ubicaciones`' "Nueva Ubicación" form now uses the same address-
  autocomplete + map picker as the asado form (extracted into a shared
  `_location_picker.html` partial), and Nombre/Dirección/coordinates
  are all required there — a saved location needs a real address and
  coordinates to be useful as a future quick-fill.
- The address/map picker (both `/ubicaciones` and the asado form) now
  shows the picked coordinates as a read-only reference line under the
  address field, instead of only storing them invisibly.
- "Ubicaciones Existentes" redesigned as a compact spreadsheet-style
  table (one row per saved location, editable cells, a 💾 per row)
  instead of a stacked card per location.
- Both spreadsheet tables (Ubicaciones Existentes, Base de Asados) made
  noticeably more compact horizontally: tighter cell padding, Latitud/
  Longitud merged into one narrow "Coordenadas" column (Ubicaciones),
  "Agregada por" moved from its own column to a tooltip, and Base de
  Asados' longest headers abbreviated on-screen (CSV export headers
  unchanged). The number-spinner arrows on Latitud/Longitud were also
  removed — not useful on a coordinate field.
- Base de Asados' Tipo Carne/Ubicación columns now truncate long values
  with an ellipsis (full text on hover) instead of wrapping onto
  multiple lines — keeps every row a single, consistent height.
- A small version tracker + personal dedication in the footer of every
  page ("v0.11.0 — 'Soñás la hoguera donde siempre sos la leña'
  (Indio, 1949-2026)").
### Changed
- **Schema change**: two new tables, `activity_log`/`activity_log_changes`
  and `locations` — requires re-running `init_db()` (wipes local data)
  before this version will run.

## [0.10.0] - 2026-08-04
### Added
- Deployed to PythonAnywhere: **https://asados.pythonanywhere.com**
  (Phase 6). Hosted under a dedicated `asados` PythonAnywhere account
  rather than a personal one, for a clean project URL.
- Live site currently runs a fresh/empty database for testing — the
  195 real local asados haven't been migrated over yet.
- Home page: Fecha filter is now a proper date-range calendar (pick a
  start/end day, range highlights like an airline site), plus new Año
  and Mes filters (Mes alone matches that calendar month across every
  year).
- An asado can now have more than one Tipo de Carne (minimum one) —
  only the highest-weight selection counts toward points, but every
  selected type is saved and shown (Base de Asados/CSV join them with
  "; ").
### Changed
- **Schema change**: `asados.tipo_carne` column removed, replaced by a
  new `asado_tipo_carne` table — requires re-running `init_db()` (wipes
  local data) before this version will run.

## [0.9.0] - 2026-08-02 — "v0.9 beta"
### Added
- Automatic database backups: every new asado now triggers a safe,
  consistent snapshot of `asados.db` into `backups/` (`backup_db.py`,
  using SQLite's own online-backup API, not a plain file copy).
### Changed
- Mobile responsiveness pass (Phase 5): larger touch targets on nav
  links, a bigger/more usable map picker on small screens.
- Removed the 86MB reference PDF from git tracking (kept locally in
  `extras/`, no longer bloating the repo).

## [0.8.0] - 2026-07-31 — "Old Money Texas Classic"
### Changed
- Full visual redesign: dark walnut-wood/leather color palette with a
  burgundy/scarlet accent, replacing the original light theme — informed
  by a direct study of *The Designer's Dictionary of Color* (Sean Adams).
- Headings switched to 'EB Garamond'; tightened spacing across cards,
  forms, and tables that had been relying on browser-default margins.

## [0.7.0] - 2026-07-31 — "Editar Asados"
### Added
- Edit and delete for existing asados (Phase 3): any logged-in user can
  edit any asado; deleting is admin-only, with confirmation.
- `_asado_form.html`: the create and edit forms now share one partial
  instead of two copies that could drift apart.
- CSRF protection on every POST route (hand-rolled token check).
- Pagination on the home page and Base de Asados.
- `seed_random_asados.py` — fills the DB with random test data for
  trying out filters/exports without typing real entries by hand.

## [0.6.0] - 2026-07-31 — "Base de Datos descargable"
### Added
- "Base de Asados": a flat, spreadsheet-style view (one row per
  participation) with CSV export.
- The individual weights behind each participation's points are now
  frozen and stored (not just the final points total), so a later
  change to `config.py`'s weights can't retroactively make old numbers
  unexplainable.

## [0.5.0] - 2026-07-31 — "Login with config"
### Added
- User accounts now have a `role` (`admin`/`normal`) and a display
  `name`, separate from the login `username`.
- `/config` "Configuración" page: everyone can edit their own
  name/password; admins can create or delete accounts from the browser
  instead of only via `create_user.py`.

## [0.4.0] - 2026-07-31 — "Login v1"
### Added
- Phase 2: session-based username/password login. The whole app now
  requires signing in.

## [0.3.0] - 2026-07-30/31 — "Formula literal"
### Changed
- The points formula became a single literal, evaluable string in
  `config.py`, read by both the real calculation and the live on-screen
  preview — closing a "formula lives in two places" drift risk that had
  bitten the project once already.

## [0.2.0] - 2026-07-30 — "Mapa"
### Added
- Location picker: address autocomplete + an interactive map (Leaflet +
  OpenStreetMap/Nominatim) for setting an asado's coordinates.

## [0.1.0] - 2026-07-30 — "Phase 1: initial working app"
### Added
- Initial working app: the core `asados` data model, a Flask backend,
  and plain HTML pages to add and list entries.
### Fixed
- A `.gitignore` whitespace bug that had let `asados.db` and
  `__pycache__` get committed despite being "excluded."
