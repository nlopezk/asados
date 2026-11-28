-- =====================================================================
-- schema.sql
-- This file defines the STRUCTURE of our database (the "blueprint").
-- It does NOT contain any actual data — just the shape of the tables.
--
-- ⚠️  THIS FILE IS FOR CREATING A **FRESH, EMPTY** DATABASE ONLY.
-- It opens with DROP TABLE. Running it (via app.py's init_db()) against
-- the real asados.db DESTROYS the group's entire history — 239 asados
-- of real, irreplaceable data, locally AND on PythonAnywhere.
-- To change the shape of a database that already holds data, write an
-- additive migration script instead; migrate_add_cortes.py is the
-- worked example to copy. See CLAUDE.md for the full rule.
-- =====================================================================

-- Drop tables first if they already exist, so we can re-run this file
-- safely during development without errors. (In production you would NOT
-- do this, since it deletes all existing data!)
-- ORDER MATTERS: children before parents. get_db() runs
-- PRAGMA foreign_keys = ON, so dropping a parent while a child still
-- references it fails. Any new child table of `asados` goes above it.
DROP TABLE IF EXISTS activity_log_changes;
DROP TABLE IF EXISTS activity_log;
DROP TABLE IF EXISTS asado_tipo_carne;
DROP TABLE IF EXISTS asado_fotos;
DROP TABLE IF EXISTS asado_cortes;
DROP TABLE IF EXISTS participations;
DROP TABLE IF EXISTS asados;
DROP TABLE IF EXISTS locations;
DROP TABLE IF EXISTS users;

-- ---------------------------------------------------------------------
-- USERS TABLE
-- One row per MEMBER of this group — a person who takes part in its
-- asados. Since v2.0 this file is ONE GROUP's database
-- (groups/<slug>.db) and LOGINS live elsewhere, in accounts.db (see
-- accounts_schema.sql); accounts.db's memberships table says which
-- login is which row here. The table stayed here, instead of moving to
-- accounts.db, because participations/activity_log/locations all have
-- FOREIGN KEYs to it, and SQLite only enforces those within one file.
-- ---------------------------------------------------------------------
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- unique numeric ID, auto-generated
    -- A COPY of the member's login username (the real one is
    -- accounts.username), kept because Base de Asados, its CSV export
    -- and the admin table in /config show it. Usernames can't be
    -- changed, so the copy can't drift.
    username TEXT UNIQUE NOT NULL,
    -- LEGACY, ALWAYS '' since v2.0. Password hashes live only in
    -- accounts.db now; migrate_to_groups.py blanked the ones that used
    -- to be here. The column is kept (rather than dropped) because it
    -- is NOT NULL in every group database that already exists, and
    -- keeping one identical schema across old and new group files is
    -- worth more than tidying away one empty column. Never read it,
    -- and always write '' (see accounts.create_member_account()).
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,                    -- display name, e.g. "Don Nicola" (separate from the login username)
    -- "admin" can create/delete accounts from the Configuración page;
    -- "normal" can only edit their own name/password there.
    role TEXT NOT NULL DEFAULT 'normal' CHECK (role IN ('admin', 'normal'))
);

-- ---------------------------------------------------------------------
-- ASADOS TABLE
-- One row per asado EVENT. This holds the facts that are shared by
-- everyone who attended (date, meat type, location, etc.) — i.e. things
-- that don't depend on which specific person we're talking about.
-- ---------------------------------------------------------------------
CREATE TABLE asados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,                -- stored as 'YYYY-MM-DD' text (SQLite has no native date type)
    nombre TEXT NOT NULL,              -- the fun/creative name of the asado
    description TEXT,                  -- optional (no NOT NULL constraint), can be empty
    -- Tipo de Carne is NOT a column here — an asado can have MULTIPLE
    -- meat types (see the asado_tipo_carne table below), so the list of
    -- types themselves lives there. tipo_carne_weight below is still a
    -- single number, though: whichever selected type has the HIGHEST
    -- weight is the one that actually feeds the points formula (a
    -- deliberate rule — see asado_tipo_carne's comment for the reasoning).
    coccion TEXT NOT NULL,             -- e.g. "A las brasas", "Ahumado"
    superficie TEXT NOT NULL,          -- e.g. "Parrilla", "Plancha", "Disco"
    local TEXT NOT NULL,               -- e.g. "Casa", "Restaurante", "Quincho"
    location TEXT,                     -- free text: address / place name (optional)
    latitude REAL,                     -- geographic coordinate from the map picker (optional)
    longitude REAL,                    -- geographic coordinate from the map picker (optional)
    people INTEGER,                    -- total headcount at the asado
    total_weight REAL,                 -- total kg of meat (REAL = decimal number in SQLite)

    -- The 4 numeric weights (from config.py's TIPO_CARNE_WEIGHTS etc.)
    -- that fed into every participant's points calculation for THIS
    -- asado, looked up and FROZEN here at creation time — same
    -- reasoning as participations.points below: if config.py's weights
    -- change later, old entries keep a record of what weight actually
    -- produced their points, instead of only being reconstructable by
    -- re-looking-up the (possibly since-changed) current weights.
    -- tipo_carne_weight specifically is the MAX across every selected
    -- type in asado_tipo_carne, not any one type's own weight.
    tipo_carne_weight REAL,
    coccion_weight REAL,
    superficie_weight REAL,
    local_weight REAL,

    -- 'planificado' or 'confirmado' (see GLOSSARY.md and
    -- docs/adr/0001-planned-asados-score-on-confirmation.md). Decided on
    -- EVERY save by asado_record.status_for(): saved on or after the
    -- asado's date -> 'confirmado', otherwise 'planificado'. Only
    -- confirmed asados count toward any points total, standings, chart
    -- or the CSV export. "Por confirmar" is NOT a third stored value:
    -- it's a planned asado whose date has since arrived, worked out when
    -- displayed (asado_record.estado()), because it changes at midnight
    -- with nobody saving anything.
    -- Last column because migrate_add_asado_status.py adds it to existing
    -- databases with ALTER TABLE ADD COLUMN, which always appends; the
    -- DEFAULT is what that migration gives every existing row (the
    -- migration then marks future-dated ones 'planificado').
    status TEXT NOT NULL DEFAULT 'confirmado' CHECK (status IN ('planificado', 'confirmado'))
);

-- ---------------------------------------------------------------------
-- ASADO_TIPO_CARNE TABLE  (another "junction" table, same idea as
-- participations below, just linking asados to MEAT TYPES instead of
-- USERS)
-- One row per (asado, tipo de carne) pair — an asado can have more than
-- one meat type (minimum one), e.g. both "Cordero" and "Pollo" at the
-- same event. Each row freezes THAT type's own weight at creation time,
-- for the same reason points/weights are frozen everywhere else in this
-- app: `asados.tipo_carne_weight` only stores the WINNING (highest)
-- weight, since only the biggest one actually feeds the points formula
-- — but keeping every selected type's own weight here means Base de
-- Asados/CSV can still show the complete picture of what was chosen and
-- why one weight won, not just the final number.
-- ---------------------------------------------------------------------
CREATE TABLE asado_tipo_carne (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asado_id INTEGER NOT NULL,
    tipo_carne TEXT NOT NULL,          -- e.g. "Vacío", "Chorizo", etc.
    tipo_carne_weight REAL NOT NULL,   -- THIS type's own frozen weight (not necessarily the max)

    FOREIGN KEY (asado_id) REFERENCES asados (id)
);

-- ---------------------------------------------------------------------
-- ASADO_CORTES TABLE
-- One row per (asado, individual beef cut) pair — "Lomo Vetado",
-- "Punta de Ganso", etc. This is a SECOND, FINER dimension sitting
-- underneath asado_tipo_carne's category ("Corte de Vacuno (Lomo,
-- Tira, Vacío)"), not a replacement for it: the category still says
-- what KIND of meat, these say exactly which cuts of it.
--
-- NOTE THE COLUMN THAT ISN'T HERE: there is no `corte_weight`.
-- asado_tipo_carne has one because its categories genuinely feed the
-- points formula, and each selected type's weight is frozen at write
-- time so history stays reproducible. Cortes are PURELY DESCRIPTIVE —
-- they record what was actually on the grill, and nothing in
-- config.py's FORMULA, calculate_points(), get_shared_weights() or
-- /api/points ever reads this table. The missing column IS the rule,
-- stated where it can't be missed: there is no number here for a
-- future edit to accidentally start scoring. If cuts ever SHOULD
-- score, that's a deliberate new decision with its own migration.
--
-- Replaced wholesale on every edit, exactly like participations and
-- asado_tipo_carne (see edit_asado() in app.py) — so a row's id here
-- is NOT a stable reference across edits of the same asado.
-- ---------------------------------------------------------------------
CREATE TABLE asado_cortes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asado_id INTEGER NOT NULL,
    corte TEXT NOT NULL,               -- display name from config.py's CORTES_VACUNO, stored in full (same convention as asado_tipo_carne.tipo_carne) — never a slug

    FOREIGN KEY (asado_id) REFERENCES asados (id)
);

-- ---------------------------------------------------------------------
-- ASADO_FOTOS TABLE  (issue #28 - one row per photo in an asado's Galería)
-- The PHOTO itself lives on Cloudinary, not here and not on
-- PythonAnywhere's disk (docs/adr/0003-photos-live-on-cloudinary.md):
-- the free plan's 512 MB would fill up. This table only remembers which
-- Cloudinary photo belongs to which asado, who added it and when.
--
-- public_id is Cloudinary's name for the photo (e.g.
-- "brasa/live/parrilla-y-alma/412/a8f3..."), from which every size
-- (thumbnail, full screen) is built as a URL. UNIQUE because one
-- uploaded photo belongs to exactly one asado.
--
-- NOT replaced on edit, unlike participations/asado_tipo_carne/
-- asado_cortes: the asado form doesn't carry the photos, so an edit
-- that rewrote this table would silently delete them. asado_record.py
-- keeps two lists for exactly that reason (REPLACED_ON_EDIT vs
-- CHILD_TABLES). Deleting the asado DOES delete these rows (and the
-- photos on Cloudinary).
--
-- Never scores: nothing in config.py or calculate_points() reads it.
--
-- added_by is ON DELETE SET NULL, like locations.created_by: deleting a
-- member must not be blocked by, or delete, the photos they added.
-- The Portada (the photo shown on the home page's card) is simply the
-- first one added - lowest id - so there is no "is_cover" column yet.
-- ---------------------------------------------------------------------
CREATE TABLE asado_fotos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asado_id INTEGER NOT NULL,
    public_id TEXT NOT NULL UNIQUE,    -- Cloudinary's id for the photo; URLs are built from it
    width INTEGER,                     -- pixels, as uploaded (after the phone shrank it); lets the gallery reserve space before the image loads
    height INTEGER,
    added_by INTEGER,                  -- who added it (users.id); NULL once that member is deleted
    added_at TEXT NOT NULL,            -- 'YYYY-MM-DD HH:MM:SS', same plain-text-date approach as activity_log.created_at

    FOREIGN KEY (asado_id) REFERENCES asados (id),
    FOREIGN KEY (added_by) REFERENCES users (id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- PARTICIPATIONS TABLE  (the "junction" / "bridge" table)
-- One row per (user, asado) pair. This is what lets MANY users link to
-- MANY asados — a classic "many-to-many" relationship.
-- It also stores anything that's specific to THAT person's involvement:
-- their Rol, and the Points they earned for that specific asado.
-- ---------------------------------------------------------------------
CREATE TABLE participations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asado_id INTEGER NOT NULL,     -- which asado this participation belongs to
    user_id INTEGER NOT NULL,      -- which user this participation belongs to
    rol TEXT NOT NULL,             -- e.g. "Asador", "Ayudante", "Invitado", "Anfitrión"
    rol_weight REAL NOT NULL,      -- this participant's Rol weight (config.py's ROL_WEIGHTS), FROZEN like points below
    points REAL NOT NULL,          -- calculated at creation time and FROZEN (never recalculated later)

    -- FOREIGN KEY = tells the database "this column must match an id that
    -- really exists in the other table". This prevents orphaned data, like
    -- a participation pointing to an asado that doesn't exist.
    FOREIGN KEY (asado_id) REFERENCES asados (id),
    FOREIGN KEY (user_id) REFERENCES users (id)
);

-- ---------------------------------------------------------------------
-- ACTIVITY_LOG TABLE
-- One row per create/edit/delete action taken on an asado — "who did
-- what, and when" (see CLAUDE.md's "Next Features" note this
-- implements). Every user-facing route that changes an asado
-- (new_asado, edit_asado, delete_asado) writes one row here, in the
-- SAME database transaction as the change itself (see activity_log.py)
-- — so a log entry and the change it describes always succeed or fail
-- together, never one without the other.
--
-- user_id/asado_id are kept as REAL foreign keys (so the row stays
-- accurate while the user/asado it points to still exists), but with
-- ON DELETE SET NULL rather than a hard block — deleting a user account
-- or an asado should NEVER be prevented just because old log entries
-- reference it (unlike participations, which DO block a user delete —
-- see delete_user_route in app.py). actor_name/asado_nombre/asado_date
-- are FROZEN copies of that info at the moment the action happened,
-- same "freeze it so history survives later changes" pattern already
-- used for weights/points elsewhere in this app — so even after a user
-- or asado is deleted, the log entry stays fully readable ("Nico
-- eliminó el asado 'Épico Junte'") instead of showing a blank/broken
-- reference.
-- ---------------------------------------------------------------------
CREATE TABLE activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,           -- 'YYYY-MM-DD HH:MM:SS', same plain-text-date approach as asados.date
    user_id INTEGER,                   -- who performed the action (NULL if that account was later deleted)
    actor_name TEXT NOT NULL,          -- FROZEN display name at the time of the action
    asado_id INTEGER,                  -- which asado (NULL if that asado was later deleted, or IS the delete this row records)
    asado_nombre TEXT NOT NULL,        -- FROZEN asado name at the time of the action
    asado_date TEXT NOT NULL,          -- FROZEN asado date at the time of the action
    action TEXT NOT NULL CHECK (action IN ('create', 'edit', 'delete')),

    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY (asado_id) REFERENCES asados (id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- ACTIVITY_LOG_CHANGES TABLE
-- One row per individual FIELD that changed in an 'edit' action (e.g.
-- one row for "Fecha: 2026-07-10 → 2026-07-12", another for
-- "Participantes: ..."), linked back to its activity_log row. A real
-- relational table rather than one JSON/string blob column, matching
-- this app's existing preference (see asado_tipo_carne) for keeping
-- multi-value data queryable/auditable instead of concatenated text.
-- Only 'edit' actions ever populate this — 'create'/'delete' actions
-- are fully described by the single activity_log row alone (diffing
-- "nothing" against a brand-new asado, or vice versa, isn't useful).
-- ON DELETE CASCADE: if an activity_log row is ever removed, its
-- changes should go with it (nothing in the app currently deletes log
-- rows, but this keeps the schema correct regardless).
-- ---------------------------------------------------------------------
CREATE TABLE activity_log_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_id INTEGER NOT NULL,
    field_label TEXT NOT NULL,         -- human-readable Spanish label, e.g. "Fecha", "Participantes"
    old_value TEXT,                    -- NULL means the field was previously empty
    new_value TEXT,                    -- NULL means the field is now empty

    FOREIGN KEY (log_id) REFERENCES activity_log (id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- LOCATIONS TABLE
-- A reusable, user-curated pool of saved places ("Casa de Nico",
-- "Quincho El Bosque", ...) — see CLAUDE.md's "Recurring locations"
-- section. This is DELIBERATELY NOT linked to `asados` via a foreign
-- key: picking a saved location on the asado form just PREFILLS the
-- normal asados.location/latitude/longitude columns (a one-time
-- quick-fill), exactly as if you'd typed/map-picked it yourself. That
-- means later renaming or deleting a saved location here never
-- retroactively changes any asado that already used it — same
-- "frozen at the moment it was used" philosophy as weights/points
-- elsewhere in this app, just applied to convenience data instead of
-- scoring data.
--
-- Any logged-in user can add or edit a row here (same open-editing
-- philosophy as asados themselves); only an admin can delete one (see
-- admin_required on delete_location in app.py) — the same asymmetry
-- delete_asado already uses, for the same reason (removing a shared
-- resource is the one genuinely destructive action here).
-- ---------------------------------------------------------------------
CREATE TABLE locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- UNIQUE is the DB-level backstop behind the case-insensitive
    -- duplicate-name checks in create_location()/edit_location()/
    -- maybe_save_location() (two saved places with the same label would
    -- be indistinguishable in the dropdown). migrate_fix_schema_drift.py
    -- already gave existing databases this constraint when it rebuilt
    -- the table, but this line was never updated, so groups created by
    -- manage_groups.py from v2.0 on were missing it until
    -- migrate_locations_unique_name.py (which adds it to them as a
    -- unique index - the same thing to SQLite, see that file).
    name TEXT NOT NULL UNIQUE,         -- short label shown in the dropdown, e.g. "Casa de Nico"
    -- address/latitude/longitude are NOT NULL here — unlike
    -- asados.location (which stays free/optional, see schema.sql's own
    -- comment on that column), a SAVED location genuinely needs a real
    -- address AND coordinates to be useful when picked from the
    -- dropdown later; a name-only entry with no location data would be
    -- useless as a map quick-fill. Enforced at the form level too (see
    -- create_location()/edit_location() in app.py and
    -- _location_picker.html's location_required flag) — this NOT NULL
    -- is the DB-level backstop, matching how asados.nombre/coccion/etc.
    -- are already both form-required AND NOT NULL.
    address TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    created_by INTEGER,                -- who added it (nullable — NOT a hard block on deleting that user)
    created_at TEXT NOT NULL,          -- 'YYYY-MM-DD HH:MM:SS', same plain-text-date approach as elsewhere

    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- INDEXES
-- ---------------------------------------------------------------------
-- SQLite automatically indexes PRIMARY KEYs and UNIQUE columns (that's
-- why users.username already has one), but NOT foreign-key columns —
-- declaring "FOREIGN KEY (asado_id) REFERENCES asados (id)" creates no
-- index at all. Without these, every "WHERE asado_id = ?" lookup is a
-- full scan of the whole table.
--
-- That matters most for the queries this app runs in a LOOP: index()
-- fetches each asado's participants and tipo_carne with a separate
-- query per asado (see its own comment there), so a single page view
-- of 30 asados runs 60 of these lookups. At the current scale (a few
-- hundred rows) the difference is imperceptible either way — these
-- exist so that stays true as the group's history grows, and because
-- an index on a foreign key is close to free: SQLite keeps it updated
-- on write, and these tables are read far more often than written.
--
-- Deliberately NOT indexed: asados.date. Filtering/sorting by date is
-- common here, but SQLite can only use one index per table per query,
-- and the date filters are usually combined with a participant filter
-- that's better served by the participations indexes below. Worth
-- revisiting only if the asados table ever gets genuinely large.
CREATE INDEX idx_participations_asado_id ON participations (asado_id);
CREATE INDEX idx_participations_user_id ON participations (user_id);
CREATE INDEX idx_asado_tipo_carne_asado_id ON asado_tipo_carne (asado_id);
CREATE INDEX idx_asado_cortes_asado_id ON asado_cortes (asado_id);
CREATE INDEX idx_asado_fotos_asado_id ON asado_fotos (asado_id);
CREATE INDEX idx_asado_fotos_added_by ON asado_fotos (added_by);
CREATE INDEX idx_activity_log_changes_log_id ON activity_log_changes (log_id);
-- These three were missed when activity_log and locations were added,
-- and the v1.7.3 audit caught it: SQLite indexes PRIMARY KEY and
-- UNIQUE columns only, so a declared FOREIGN KEY gets nothing
-- automatically. Existing databases get them from
-- migrate_fix_schema_drift.py; these lines are what a FRESH one uses.
CREATE INDEX idx_activity_log_asado_id ON activity_log (asado_id);
CREATE INDEX idx_activity_log_user_id ON activity_log (user_id);
CREATE INDEX idx_locations_created_by ON locations (created_by);
