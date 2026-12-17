-- =====================================================================
-- accounts_schema.sql
-- The REGISTRY database (accounts.db): who can log in, which groups
-- exist, and who belongs to which group. It holds NO asado data at all
-- — every group's asados, participations, points, locations and
-- activity log live in that group's OWN database file under groups/,
-- with exactly the same shape as before (see schema.sql).
--
-- WHY TWO KINDS OF DATABASE FILE (see CLAUDE.md's "Groups" section for
-- the full story): one file per group makes it physically impossible
-- for one group's data to show up in another's pages — there is no
-- "WHERE group_id = ?" anywhere that could be forgotten, because a
-- group's queries can only ever see the one file they were opened on.
-- But a login has to be checked BEFORE we know which group someone is
-- in, so the logins themselves need one shared place. That's this file.
--
-- UNLIKE schema.sql, THIS FILE NEVER DROPS ANYTHING. Every statement is
-- "IF NOT EXISTS", so running it against an accounts.db that already
-- holds real logins is a harmless no-op — that's what lets
-- migrate_to_groups.py (and later scripts) apply it unconditionally.
-- Keep it that way: a DROP TABLE here would wipe every login on the
-- site, for every group at once.
-- =====================================================================

-- ---------------------------------------------------------------------
-- ACCOUNTS — one row per LOGIN (a username + password).
-- ---------------------------------------------------------------------
-- This is the only place a password hash lives from v2.0 on. Each
-- group's own `users` table still has one row per MEMBER (display name,
-- role, colour, and what every participation points at) — an account is
-- "can log in", a member is "is part of this group's competition".
-- memberships below is what joins the two.
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- COLLATE NOCASE: unique and looked up case-INsensitively. With one
    -- login page for every group, "Nico" in one group and "nico" in
    -- another would be two different accounts that look identical to a
    -- human — refusing the second one up front is much less confusing
    -- than working out later which one someone meant.
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,   -- never the password itself; see create_user.py
    created_at TEXT NOT NULL,      -- 'YYYY-MM-DD HH:MM:SS', same format as activity_log
    -- STAFF: may open the BACKOFFICE (/backoffice), where the site-wide
    -- scoring settings are changed. Site-wide, not per group: the
    -- settings it guards are shared by every group. 0 = no, 1 = yes.
    -- Switched on and off ONLY from the terminal
    -- (`python manage_groups.py staff <username> on|off`): there is no
    -- web page that grants it, so having a terminal on the server stays
    -- the root of every power on the site. Added to existing databases
    -- by migrate_add_backoffice.py.
    is_staff INTEGER NOT NULL DEFAULT 0 CHECK (is_staff IN (0, 1))
);

-- ---------------------------------------------------------------------
-- ASADO_GROUPS — one row per group (e.g. "Parrilla y Alma").
-- ---------------------------------------------------------------------
-- Named asado_groups, not "groups": GROUPS is an SQL keyword in SQLite
-- (window-function frames), and a table named after a keyword works
-- right up until some query puts it in exactly the wrong place.
CREATE TABLE IF NOT EXISTS asado_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The group's permanent short id, e.g. "parrilla-y-alma". It also
    -- NAMES THE DATABASE FILE (groups/<slug>.db), which is why it never
    -- changes after creation — renaming the file is not something the
    -- app knows how to do. Only lowercase letters, digits and single
    -- hyphens are allowed (checked in accounts.py's SLUG_PATTERN), so a
    -- slug can never contain "..", "/" or anything else that would let
    -- it point at a file outside groups/.
    slug TEXT NOT NULL UNIQUE,
    -- The display name, e.g. "Parrilla y Alma". Free to change at any
    -- time — nothing refers to it except what's shown on screen.
    name TEXT NOT NULL,
    -- Per-group secret for /export/base-asados.csv (the Google Sheets /
    -- Looker Studio feed). One per group, so a leaked Sheets link can
    -- only ever expose that one group. It replaces export_token.txt;
    -- the migration copies the old file's value into the first group,
    -- so existing Sheets formulas keep working unchanged.
    export_token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- MEMBERSHIPS — which account is which member of which group.
-- ---------------------------------------------------------------------
-- member_id is a users.id INSIDE that group's own database file. It
-- can't be a real FOREIGN KEY: SQLite only enforces foreign keys within
-- one database file, and that row lives in a different one. app.py
-- therefore treats a membership whose member row is missing as "not
-- in any group" rather than trusting it.
--
-- The table already allows one account in SEVERAL groups (only the
-- pair account+group has to be unique). "One account, one group" is
-- for now a rule in the CODE (see accounts.py), not in this schema, on
-- purpose: lifting it later is then a code change, never a migration —
-- SQLite can't remove a UNIQUE constraint without rebuilding the table.
CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    -- Also serves as the index for "which groups is this account in?"
    -- (the lookup made on every request): SQLite can use a UNIQUE
    -- constraint's automatic index for any query on its LEADING
    -- column, so a separate index on account_id would be redundant.
    UNIQUE (account_id, group_id),
    -- One member row can belong to at most one login.
    UNIQUE (group_id, member_id),
    FOREIGN KEY (account_id) REFERENCES accounts (id),
    FOREIGN KEY (group_id) REFERENCES asado_groups (id)
);

-- =====================================================================
-- THE BACKOFFICE'S SETTINGS (migrate_add_backoffice.py, Dec 2026)
-- =====================================================================
-- Until then the scoring weights lived in config.py, so changing one
-- meant editing code and deploying. They now live HERE, in the
-- site-wide file, and staff change them from /backoffice. They are
-- GLOBAL: every group scores with the same values (a per-group override
-- would be a later, deliberate decision).
--
-- WHAT DID NOT MOVE: the FORMULA itself stays in config.py. It runs
-- through eval(), which is only safe because only the developer writes
-- it; a formula typed into a web page would be code typed into a web
-- page. See docs/adr/0004-scoring-settings-live-in-the-database.md.
--
-- Changing a weight here never touches a stored point: every asado
-- FREEZES the weights it was saved with (see schema.sql). A new value
-- applies from the next save onwards, in every group.

-- ---------------------------------------------------------------------
-- CATEGORIAS — every option of every scored variable, with its weight.
-- ---------------------------------------------------------------------
-- One table for all five variables (rather than five tables) because
-- they behave identically: a name, a weight, active or retired. The
-- two columns only Tipo de Carne uses (icono, abre_cortes) are simply
-- left at their defaults for the others.
CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- Which variable of the FORMULA this option feeds. The CHECK is the
    -- same list as config.py's VARIABLE_LABELS keys.
    variable TEXT NOT NULL CHECK (variable IN ('carne', 'coccion', 'superficie', 'local', 'rol')),
    -- Exactly the text STORED in every group's asados (asados.coccion,
    -- asado_tipo_carne.tipo_carne, participations.rol...). That's why it
    -- can't be edited from the backoffice yet: renaming it here alone
    -- would orphan every asado that already uses the old text.
    -- COLLATE NOCASE on the UNIQUE: "Pollo" and "pollo" would look like
    -- the same option to a person picking from a list.
    nombre TEXT NOT NULL COLLATE NOCASE,
    -- 0 to 10, at most 2 decimals (ajustes.parse_peso() enforces the
    -- decimals; the CHECK is the last-resort backstop for the range).
    peso REAL NOT NULL CHECK (peso >= 0 AND peso <= 10),
    -- Tipo de Carne only: the emoji shown beside its name (never
    -- instead of it). NULL = none (the beef categories that open the
    -- cow diagram have none on purpose).
    icono TEXT,
    -- Tipo de Carne only: 1 if choosing it opens the cow diagram / cut
    -- picker (was config.py's CATEGORIAS_CON_DESPIECE).
    abre_cortes INTEGER NOT NULL DEFAULT 0 CHECK (abre_cortes IN (0, 1)),
    -- 0 = RETIRED: no longer offered for new asados, but still known -
    -- old asados that use it keep showing it, and can still be edited
    -- and saved with it (they keep its last weight). Never deleted, for
    -- exactly that reason.
    activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
    -- Display order inside its variable (the order the dropdowns show).
    orden INTEGER NOT NULL,
    UNIQUE (variable, nombre)
);

-- ---------------------------------------------------------------------
-- AJUSTES_REGISTRO — every change made in the backoffice.
-- ---------------------------------------------------------------------
-- One row per changed FIELD (same shape as a group's
-- activity_log_changes): "Cocción · Gas · peso: 0,7 -> 0,8, by nlopezk".
-- There is no "restore" button: to undo, edit the value back, which is
-- itself logged.
CREATE TABLE IF NOT EXISTS ajustes_registro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,          -- 'YYYY-MM-DD HH:MM:SS'
    -- Who did it. ON DELETE SET NULL, plus the frozen `actor` text: the
    -- log must stay readable after the account is gone (same pattern as
    -- activity_log.actor_name).
    account_id INTEGER REFERENCES accounts (id) ON DELETE SET NULL,
    actor TEXT NOT NULL,
    seccion TEXT NOT NULL,             -- 'Puntos' (later also 'Cortes', 'Calculadora')
    objeto TEXT NOT NULL,              -- what was changed, e.g. 'Cocción · Gas'
    campo TEXT NOT NULL,               -- which field, e.g. 'peso', 'activa', 'creada'
    antes TEXT,                        -- NULL for something newly created
    despues TEXT
);

-- Every foreign key gets an index (SQLite only indexes PRIMARY KEY and
-- UNIQUE columns by itself - see CLAUDE.md, the v1.0.0 audit).
CREATE INDEX IF NOT EXISTS idx_ajustes_registro_account_id ON ajustes_registro (account_id);

-- =====================================================================
-- PROFILE SETTINGS (Dec 2026): the profile's LEVELS and BADGES, edited
-- by staff from the backoffice (/backoffice/perfil, ajustes_perfil.py).
-- Until then they were config.py's LEVELS and badges.py's BADGES list.
--
-- Unlike the scoring weights, NOTHING is frozen from these: a member's
-- level and badges are COMPUTED on every profile visit from what's
-- already recorded (badges.py, profiles.py). So a change here applies
-- at once to everybody, including what was already earned - the
-- backoffice's confirmation page says so before saving.
-- =====================================================================

-- ---------------------------------------------------------------------
-- NIVELES — "El camino del fuego": a level per points threshold.
-- ---------------------------------------------------------------------
-- A level's NUMBER isn't stored: it's its place when sorted by `desde`
-- (1 = the lowest). The lowest level must start at 0 points, so every
-- member always has one; ajustes_perfil.py enforces that, since a
-- CHECK can't look at other rows.
CREATE TABLE IF NOT EXISTS niveles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    desde REAL NOT NULL UNIQUE CHECK (desde >= 0)   -- from how many points
);

-- ---------------------------------------------------------------------
-- INSIGNIAS — the badges.
-- ---------------------------------------------------------------------
-- What a badge COUNTS (`tipo`) is fixed code in badges.py; staff choose
-- the goal (`meta`), the name, the medal and the icon, and can add a
-- new badge of an existing tipo ("100 asados"). The rule and the story
-- a member reads are written from tipo + meta (ajustes_perfil.py), so
-- changing the goal can never leave a sentence quoting the old number.
CREATE TABLE IF NOT EXISTS insignias (
    -- Fixed identifier: HTML ids and tests use it. The first twelve kept
    -- badges.py's ids ('ten_asados'...); new ones get 'insignia-<n>'.
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL COLLATE NOCASE UNIQUE,
    tipo TEXT NOT NULL CHECK (tipo IN ('asados', 'fire', 'cuts', 'places', 'photos', 'streak', 'tenure')),
    meta INTEGER NOT NULL CHECK (meta >= 1 AND meta <= 1000),
    medalla TEXT NOT NULL CHECK (medalla IN ('gold', 'silver', 'bronze')),
    icono TEXT NOT NULL,                -- a name from templates/_icons.html
    -- Retired badges stop being shown or computed. Never deleted, so
    -- reactivating one brings it back as it was.
    activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
    orden INTEGER NOT NULL
);
