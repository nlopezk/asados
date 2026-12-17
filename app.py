# =====================================================================
# app.py
# This is the "brain" of our web app. It uses Flask to:
#   1. Define URLs ("routes") that respond when someone visits them.
#   2. Talk to the SQLite database to read/write asado data.
#   3. Render HTML templates (in the templates/ folder) to show pages.
#
# Flask concept in one sentence: every function decorated with
# @app.route(...) runs when a browser visits that URL.
# =====================================================================

import sqlite3                     # Python's built-in library to talk to SQLite databases
import os
import csv
import io
import functools
import collections
import unicodedata
import secrets                     # unguessable CSRF tokens + the export-token comparison
import re
# Python's built-in month-grid maths, for the home page's calendar (#5).
# Imported under another name because "calendar" reads like one of this
# file's own variables.
import calendar as pycalendar
from datetime import date          # "today" for the profile page's monthly bar chart — see build_user_monthly_chart_data()
from urllib.parse import urlparse  # checking login's ?next= stays on this site — see is_safe_next_url()
from flask import Flask, render_template, request, redirect, url_for, g, jsonify, session, Response
from werkzeug.security import check_password_hash, generate_password_hash
from config import (
    FORMULA, VARIABLE_LABELS,
    # Descriptive-only, never scored — see config.py's NON-SCORING banner.
    CORTES_VACUNO,
)
# The scoring SETTINGS (every option of every variable and its weight)
# live in accounts.db since Dec 2026, changed from the backoffice - see
# ajustes.py, and current_puntos() below for how a request reads them.
import ajustes
import backoffice                   # the staff-only "site" at /backoffice - see backoffice.py
from backup_db import backup_database
from activity_log import now_timestamp
# Saving, editing and deleting an asado (and its child rows, frozen
# weights and activity log) all live in asado_record.py since 2.1.0 -
# the routes below only handle the HTTP side. parse_decimal moved there
# with it; /ubicaciones uses it too.
import asado_record
from asado_record import parse_decimal
import fotos                        # asado photos on Cloudinary (issue #28) - see fotos.py
import profiles                     # the member profile: points, level, badges, history (issue #34)
import wrapped                      # the June/December "Brasa Wrapped" (issue #39) - see wrapped.py
import calculadora                  # the Calculadora de Asado (how much to buy) - see calculadora.py
from accounts import (
    connect_existing, group_db_path, find_account_by_username, resolve_membership,
    find_group_by_export_token, create_member_account, delete_member_account,
)

# ---------------------------------------------------------------------
# WHERE THE DATA LIVES (v2.0: one database per group)
# ---------------------------------------------------------------------
# Until v1.7 this app had ONE database file, asados.db. It now has:
#   * ACCOUNTS_DATABASE — logins, the list of groups, and who belongs
#     to which group (see accounts_schema.sql / accounts.py), and
#   * one file per group under GROUPS_DIR (groups/<slug>.db), each with
#     exactly the old asados.db schema (see schema.sql).
# Every request works on ONE group's file, chosen from who is logged in
# (see load_logged_in_user() and current_group() below) — so a group's
# pages physically cannot read another group's asados: there's no
# "WHERE group_id = ?" anywhere that could be forgotten.
#
# These are module-level settings (not imported constants) so a test
# can point them at throwaway copies.
ACCOUNTS_DATABASE = "accounts.db"
GROUPS_DIR = "groups"
# Automatic backups go to backups/<group-slug>/, one folder per group,
# so retention (backup_db.py's pruning) is counted per group too.
BACKUP_ROOT = "backups"

# Shown in the small footer on every page (see base.html) — bumped by
# hand alongside CHANGELOG.md and the matching git tag each time a
# version is cut (see CLAUDE.md). Nothing ties these three together
# automatically; forgetting to bump this is a real, easy-to-repeat
# mistake, so check it specifically before tagging a new release.
VERSION = "3.4.0"

# How many rows to show per page before showing a "next" arrow, on the
# home page and on Base de Asados respectively. Base de Asados can show
# more per page since each row is much narrower (a spreadsheet line)
# than a full asado card.
INDEX_PAGE_SIZE = 30
BASE_ASADOS_PAGE_SIZE = 100
ACTIVITY_LOG_PAGE_SIZE = 30

# For the home page's "Mes" filter dropdown. Kept as a plain number
# (label) rather than a Spanish month name, to save space in the filter
# bar. Values stay zero-padded ("01".."12") on purpose — SQLite's
# strftime('%m', ...) always returns a zero-padded month, so the
# filter's WHERE clause can compare these values directly without any
# extra padding logic.
MESES = [(f"{m:02d}", str(m)) for m in range(1, 13)]

# For the Resumen page's "Semestre" filter. The cut is by CALENDAR half:
# 1st = January 1 through June 30, 2nd = July 1 through December 31.
# Values are matched against SQLite's strftime('%m', date), which always
# returns a zero-padded month ("01".."12") — so a plain string
# comparison against '06'/'07' works correctly here (all values are the
# same width, making lexical and numeric order identical). Same
# zero-padding reasoning as MESES above.
SEMESTRES = [
    ("1", "1° (ene–jun)"),
    ("2", "2° (jul–dic)"),
]

# ---------------------------------------------------------------------
# "RESUMEN" (standings table) — allowed sort columns
# ---------------------------------------------------------------------
# Maps the ?sort= value in the URL to the SQL expression to ORDER BY.
# This mapping is a SECURITY BOUNDARY, not just a convenience: the sort
# column can't be parameterized with a "?" placeholder the way values
# are everywhere else in this file (SQL placeholders work for values,
# never for identifiers/expressions), so it HAS to be concatenated into
# the query string. Concatenating the raw query param would be a
# straightforward SQL injection hole. Looking the user's input up as a
# KEY here means only these nine hard-coded expressions can ever reach
# the database — anything else falls back to the default. Never replace
# this with the raw ?sort= value, and keep any new column going through
# this same dict.
# "Only asados that count": every query that ADDS UP points or counts
# asados (Resumen's table and chart, the home summary cards, a profile's
# tiles, ranking and monthly chart, the CSV export) must include this.
# A planned asado earns nothing until a member confirms it - see
# GLOSSARY.md and docs/adr/0001-planned-asados-score-on-confirmation.md.
# Pages that LIST asados (home list, an asado's page, Base de Asados, a
# profile's history) show planned ones too, with their label, and so
# deliberately don't use it. A hard-coded literal, never built from
# anything submitted, so it's safe to paste into SQL.
# Defined in asado_record.py since the Wrapped (#39), so modules that
# can't import app.py share the exact same text; same value as before.
ONLY_CONFIRMED = asado_record.ONLY_CONFIRMED

RESUMEN_SORT_COLUMNS = {
    "usuario": "users.name",
    "participaciones": "COUNT(participations.id)",
    "carne": "SUM(asados.tipo_carne_weight)",
    "coccion": "SUM(asados.coccion_weight)",
    "superficie": "SUM(asados.superficie_weight)",
    "local": "SUM(asados.local_weight)",
    "rol": "SUM(participations.rol_weight)",
    "promedio": "AVG(participations.points)",
    "total": "SUM(participations.points)",
}

# Sorted by total points, highest first — it's a standings table, so the
# leader belongs on top before anyone touches a header.
RESUMEN_DEFAULT_SORT = "total"
RESUMEN_DEFAULT_DIRECTION = "desc"

# ---------------------------------------------------------------------
# USER COLOR — one identity color per user, shared across the WHOLE app
# ---------------------------------------------------------------------
# Originally built just for the Resumen chart (hence the name that
# stuck on the variable below), then reused as-is for the small color
# swatch next to a name in Resumen's table and next to each participant
# on the home page — deliberately the SAME palette and the SAME
# assignment rule everywhere, via get_user_color() below, rather than
# three places independently deciding "what color is this person."
# Recoloring the app, or extending it to a 4th place (Base de Asados?
# view_asado.html?), means calling get_user_color() there too — never
# re-deriving a color inline.
#
# This is a CATEGORICAL palette (identity: which user), 8 fixed hues in
# a fixed order — never generated, never reassigned by row position.
# REDONE FOR THE LIGHT BRASA THEME (3.0.0, issue #23). The old palette
# (the dataviz skill's dark-surface hues) was validated on the walnut
# cards; on Brasa's cream Pergamino (#F3EBDC) four of its eight slots
# fell under the 3:1 contrast floor (yellow and violet 2.6:1). These
# eight are darker, slightly earthy versions chosen for the cream page,
# checked with a small script (contrast + CIELAB distance, also under
# simulated colour blindness, Machado 2009):
#   - every slot is at least 3.86:1 on Pergamino and 4.28:1 on Papel
#     (#FBF7EF, the cards), so no slot needs the "legal only with a
#     name beside it" exception the old palette needed for two slots;
#   - none is close to the brand burgundy (#6B1D1A), which marks
#     "active" in the UI and must not read as a person;
#   - the ORDER was searched (all 5040 orderings after blue) to maximise
#     the worst difference between NEIGHBOURING slots - the gate that
#     matters for a line chart or a list of swatches: ΔE >= 30 between
#     every adjacent pair for normal, red-green (deutan, protan) and
#     blue-yellow (tritan) colour vision. Non-adjacent pairs can still be
#     close under colour blindness (orange/ochre/green), which is why a
#     colour still never stands alone: the name is always beside it.
# People's colours changed with this (agreed: nobody was attached to
# theirs). Re-run the same checks if the page colour changes again.
#
# Indexed by (user_id - 1) % 8 in get_user_color() below, NOT by row/
# sort position — "color follows the entity, never its rank" (dataviz
# skill). A user keeps the same color for as long as their account
# exists, regardless of another user being added or deleted, or of how
# any given table happens to be sorted at the moment. Past 8 users the
# palette repeats (two people would share a color) — a real limit
# worth revisiting with the same six-checks validator if this group
# ever grows past 8 active accounts, not something to silently patch
# by generating a 9th hue.
USER_COLOR_PALETTE = [
    "#2f6db5",  # 1 blue     4.5:1 on Pergamino
    "#c0561c",  # 2 orange   3.9:1
    "#5d6b78",  # 3 slate    4.6:1
    "#9a6d00",  # 4 ochre    3.9:1
    "#11806a",  # 5 teal     4.1:1
    "#6c55c2",  # 6 violet   4.8:1
    "#b3367a",  # 7 magenta  4.8:1
    "#4f7f1f",  # 8 green    4.0:1
]


def get_user_color(user_id):
    """THE single place that decides what color a user is, anywhere in
    this app — the chart, the Resumen table, the home page's
    participant lists, and anywhere added later all call this instead
    of indexing USER_COLOR_PALETTE themselves. Also injected into every
    Jinja template as user_color() (see inject_user_color() below), so
    a template can call {{ user_color(row.user_id) }} directly without
    app.py needing to pre-compute a "color" field into every query
    result first."""
    return USER_COLOR_PALETTE[(user_id - 1) % len(USER_COLOR_PALETTE)]


def parse_page_number(value):
    """
    Reads a ?page= query param into a valid page number (an integer,
    at least 1). Falls back to 1 for anything invalid — a missing page
    param, non-numeric text, or a negative/zero number — rather than
    raising an error, since this only affects which page you land on,
    never whether the page loads at all.
    """
    try:
        page = int(value)
    except (TypeError, ValueError):
        return 1
    return page if page >= 1 else 1


# parse_decimal() - accepting "2,5" as well as "2.5" - lives in
# asado_record.py since 2.1.0 (imported at the top of this file).

# ---------------------------------------------------------------------
# "BASE DE ASADOS" QUERY (spreadsheet-style export)
# ---------------------------------------------------------------------
# ONE ROW PER PARTICIPATION, with that participation's asado/user info
# joined in — NOT one row per asado. An asado with 5 participants
# produces 5 rows here, each repeating that asado's date/nombre/etc.
# This is intentional: it's the flat, "spreadsheet" shape you'd want
# for a CSV export (one line per person-at-an-asado), as opposed to
# index.html's one-card-per-asado view.
#
# LEFT JOIN (not JOIN) in both directions from participations, so a
# participation is never silently dropped even in the edge case its
# linked asado or user row is missing (schema.sql has no ON DELETE
# CASCADE, so this can't currently happen through the app's own UI, but
# a LEFT JOIN costs nothing and is the safer default for an "export
# everything" view).
#
# tipo_carne is the odd one out here: an asado can have MULTIPLE meat
# types (asado_tipo_carne table), but this query's grain is one row per
# PARTICIPATION — so the nested subquery below GROUP_CONCATs every
# selected type for an asado into one "Cordero; Pollo" string FIRST
# (per asado_id), and only THEN that single pre-joined string gets
# LEFT JOINed onto each participation row, same as any other asado-level
# column here. The inner "ORDER BY id" before GROUP_CONCAT keeps the
# types listed in the order they were originally selected/saved, not
# arbitrary — GROUP_CONCAT has no ORDER BY of its own in the SQLite
# version this app targets, so a pre-sorted subquery is the accepted way
# to get consistent ordering out of it.
_BASE_ASADOS_SELECT = """
    SELECT
        participations.id AS participation_id,
        participations.asado_id AS asado_id,
        asados.date AS date,
        asados.status AS status,
        asados.nombre AS nombre,
        tipos_carne.tipo_carne_list AS tipo_carne,
        asados.tipo_carne_weight AS tipo_carne_weight,
        asados.coccion AS coccion,
        asados.coccion_weight AS coccion_weight,
        asados.superficie AS superficie,
        asados.superficie_weight AS superficie_weight,
        asados.local AS local,
        asados.local_weight AS local_weight,
        asados.location AS location,
        asados.latitude AS latitude,
        asados.longitude AS longitude,
        asados.people AS people,
        asados.total_weight AS total_weight,
        users.username AS username,
        users.name AS name,
        participations.rol AS rol,
        participations.rol_weight AS rol_weight,
        participations.points AS points
    FROM participations
    LEFT JOIN asados ON participations.asado_id = asados.id
    LEFT JOIN users ON participations.user_id = users.id
    LEFT JOIN (
        SELECT asado_id, GROUP_CONCAT(tipo_carne, '; ') AS tipo_carne_list
        FROM (SELECT asado_id, tipo_carne FROM asado_tipo_carne ORDER BY id)
        GROUP BY asado_id
    ) AS tipos_carne ON tipos_carne.asado_id = asados.id
"""
_BASE_ASADOS_ORDER = " ORDER BY asados.date DESC, participations.id"

# Two variants of ONE query (so they can't drift apart):
#   * BASE_ASADOS_QUERY - every participation, planned asados included,
#     for the on-screen Base de Asados, which shows each row's Estado.
#   * BASE_ASADOS_CSV_QUERY - CONFIRMED asados only, for both CSV
#     downloads. The CSV feeds Google Sheets and Looker Studio, which
#     read columns by POSITION, so instead of adding an Estado column
#     there (shifting every column after it), rows that don't count yet
#     are simply left out (issue #17). `status` is selected in both, but
#     the CSV writer names its columns explicitly and never prints it.
BASE_ASADOS_QUERY = _BASE_ASADOS_SELECT + _BASE_ASADOS_ORDER
BASE_ASADOS_CSV_QUERY = _BASE_ASADOS_SELECT + f" WHERE {ONLY_CONFIRMED}" + _BASE_ASADOS_ORDER

app = Flask(__name__)  # __name__ tells Flask where this file lives, for finding templates/static

# --- Session cookie hardening ------------------------------------------
# HttpOnly and SameSite=Lax are already Flask's defaults and are right
# for this app, so they aren't restated here. Secure is NOT a default,
# and the live site is served over HTTPS, so the login cookie was
# travelling without the one flag that tells a browser never to send it
# over plain HTTP.
#
# IT IS SET CONDITIONALLY, AND FAILING TO DETECT IS THE SAFE DIRECTION.
# A Secure cookie is simply never sent over http://, so hard-coding
# True would silently break login for local development on
# http://127.0.0.1:5000 — you'd type the right password and land back
# on the login page with no error to explain it. So: on when we can
# tell we're on PythonAnywhere (it sets PYTHONANYWHERE_DOMAIN in the
# web app's environment), or whenever ASADOS_HTTPS is set explicitly.
# If neither is visible, the cookie behaves exactly as it did before —
# no improvement, but nothing broken either.
#
# TO CONFIRM IT ACTUALLY APPLIED after a deploy, don't guess from the
# environment: open the live site, DevTools -> Application -> Cookies,
# and check the `session` cookie's Secure column. If it's empty, set
# ASADOS_HTTPS=1 in the PythonAnywhere Web tab's environment variables
# and Reload.
app.config["SESSION_COOKIE_SECURE"] = bool(
    os.environ.get("ASADOS_HTTPS") or os.environ.get("PYTHONANYWHERE_DOMAIN")
)

# ---------------------------------------------------------------------
# SECRET KEY (needed for login sessions)
# ---------------------------------------------------------------------
# Flask uses this key to cryptographically SIGN the session cookie it
# gives each visitor's browser — this is what lets Flask trust that a
# returning cookie hasn't been tampered with, which is how it knows
# "this browser is still logged in as user X" on every later request.
#
# We generate a random key the FIRST time the app ever runs, and save
# it to a local file (secret_key.txt, which is in .gitignore — it must
# NEVER be committed to GitHub, since anyone with it could forge login
# sessions). Every time the app starts after that, it reuses the same
# saved key, so people don't get logged out every time you restart it.
SECRET_KEY_FILE = "secret_key.txt"

if os.path.exists(SECRET_KEY_FILE):
    with open(SECRET_KEY_FILE, "r") as f:
        app.secret_key = f.read().strip()
else:
    # os.urandom(24) generates 24 random bytes — cryptographically
    # unpredictable, good for a secret key. .hex() turns it into a
    # readable string of letters/numbers we can save to a text file.
    new_key = os.urandom(24).hex()
    with open(SECRET_KEY_FILE, "w") as f:
        f.write(new_key)
    app.secret_key = new_key

# ---------------------------------------------------------------------
# EXPORT TOKEN (for the Looker Studio / Google Sheets CSV feed)
# ---------------------------------------------------------------------
# Until v2.0 this was ONE token read from export_token.txt. It is now
# one token PER GROUP, stored in accounts.db's asado_groups table (see
# accounts_schema.sql) — the token is also what tells the no-login
# export route WHICH group's data to send. migrate_to_groups.py copied
# the old file's value into the first group, so existing Sheets links
# kept working; export_token.txt itself is no longer read by anything.
# See base_asados_csv_export() below.

# --- Session cookie hardening ---------------------------------------
# SameSite=Lax tells the browser not to send our session cookie along
# with cross-site POSTs — the exact shape of a CSRF attack. Modern
# browsers already treat an unspecified SameSite as Lax, so this
# mostly makes the existing behavior EXPLICIT rather than depending on
# a browser default that older browsers don't share. It's a second
# layer behind validate_csrf_token() below, not a replacement for it.
#
# HTTPONLY (Flask's default, restated here so it's visible next to the
# others) keeps JavaScript from reading the cookie, limiting the damage
# an XSS bug could do.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
# NOT set here on purpose: SESSION_COOKIE_SECURE = True would tell the
# browser to send the cookie over HTTPS only. That's correct for the
# PythonAnywhere deployment (it serves HTTPS) but would BREAK local
# development, where you visit plain http://127.0.0.1:5000 — the
# browser would refuse to send the cookie at all and login would
# silently never stick. If this app ever gets a production-vs-dev
# config split, turning it on for production is the right move.


# ---------------------------------------------------------------------
# DATABASE CONNECTION HELPERS
# ---------------------------------------------------------------------
def current_group():
    """
    The group this request is working in, or None (not logged in, or
    logged in but not in any group).

    EVERY route that needs "which group?" asks this function — never
    the session directly. Today the answer comes from the logged-in
    account's one membership (see load_logged_in_user()); when accounts
    can belong to several groups, only the code that FILLS g.group has
    to change (a group switcher, or a group in the URL), not any route.
    """
    return g.get("group")


def use_group(group):
    """
    Makes `group` (a row with at least slug/name/id) this request's
    group. If a connection to a DIFFERENT group's file is already open,
    it's closed first — otherwise get_db() would keep handing back the
    old group's connection and a route would read the wrong group's
    data while believing it had switched. The export route is the case
    that needs this today (a logged-in user's request already has their
    own group open when a token names a different one).
    """
    old = g.get("group")
    if old is not None and old["slug"] != group["slug"]:
        db = g.pop("db", None)
        if db is not None:
            db.close()
    g.group = group


def get_db():
    """
    Returns a connection to the CURRENT GROUP's database (see
    current_group()). We store it on Flask's special 'g' object, which
    is a per-request storage box — this means we only open ONE
    connection per web request, instead of opening a new one every time
    we need data.

    Every query in this file that reads asados, participations, users,
    locations or the activity log goes through here, so they all see
    exactly one group's file and nothing else.

    connect_existing() (accounts.py) does the setup that used to live
    here and adds one rule:
      * rows behave like dictionaries (row["date"]) instead of tuples;
      * PRAGMA foreign_keys = ON — SQLite does NOT enforce FOREIGN KEY
        constraints by default, even though schema.sql declares them
        (e.g. participations.user_id REFERENCES users(id)); that PRAGMA
        has to be set on every connection, or the constraints are purely
        decorative. It's the backstop behind the explicit checks routes
        already do (like delete_user_route's participation check);
      * NEW: it refuses to CREATE a missing file. A plain
        sqlite3.connect() would silently make an empty one, which with
        one file per group would mean someone's asados quietly saved
        into a stray, empty "group".
    """
    if "db" not in g:
        group = current_group()
        if group is None:
            # A programming error, not a user one: some code path asked
            # for group data before (or without) a group being chosen.
            # Failing loudly beats guessing a group.
            raise RuntimeError("get_db() called with no current group for this request")
        g.db = connect_existing(group_db_path(group["slug"], GROUPS_DIR))
    return g.db


def get_accounts_db():
    """Connection to the registry (accounts.db): logins, groups,
    memberships. Same one-per-request pattern as get_db(), and the same
    refuse-to-create rule — a missing accounts.db means the migration
    hasn't run, which should be an error page, not an empty login list."""
    if "accounts_db" not in g:
        g.accounts_db = connect_existing(ACCOUNTS_DATABASE)
    return g.accounts_db


def current_puntos():
    """
    The site-wide scoring settings (ajustes.Puntos: every option of
    every scored variable, with its weight), read from accounts.db ONCE
    per request and kept on g, like the database connections above.

    One snapshot per request matters for saving: every weight frozen
    onto one asado then comes from the same moment, even if a staff
    member saves a change in the backoffice at that very second.
    """
    if "puntos" not in g:
        g.puntos = ajustes.cargar_puntos(get_accounts_db())
    return g.puntos


# The staff-only backoffice (/backoffice) lives in its own file and
# borrows this request's accounts.db connection - see backoffice.py's
# header for why it's handed over this way instead of imported.
backoffice.configurar(get_accounts_db)
app.register_blueprint(backoffice.bp)


@app.teardown_appcontext
def close_db(exception=None):
    """Flask automatically calls this after every request finishes,
    so we can cleanly close both database connections."""
    for key in ("db", "accounts_db"):
        db = g.pop(key, None)
        if db is not None:
            db.close()

# NOTE: init_db() used to live here, and it ran schema.sql (DROP TABLE
# included) against the one database the app used. It's gone on
# purpose: with real data in every group file, a one-liner that wipes
# whichever file is current was a loaded gun. A brand-new group's empty
# database is created by `manage_groups.py create` instead, which refuses to
# touch a file that already exists.


# ---------------------------------------------------------------------
# AUTHENTICATION HELPERS
# ---------------------------------------------------------------------

def login_required(view_function):
    """
    A DECORATOR: a function that wraps another function to add behavior
    around it. Putting @login_required above a route means "run this
    check before letting anyone reach the actual page."

    functools.wraps() preserves the original function's name/metadata,
    which Flask needs internally to tell routes apart — without it,
    Flask would get confused if you used @login_required on more than
    one route (a common gotcha worth knowing about).
    """
    @functools.wraps(view_function)
    def wrapped_view(*args, **kwargs):
        # g.user_id (the MEMBER id inside the current group — set by
        # load_logged_in_user()) rather than the session: being logged
        # in now means "a valid account AND a group to be in". An
        # account whose membership was removed has a perfectly valid
        # session cookie but no group, and must not get past here.
        if g.user_id is None:
            # Not logged in — send them to the login page. We also
            # remember where they were TRYING to go (request.path) as a
            # "next" URL, so login() can send them back there afterward.
            return redirect(url_for("login", next=request.path))
        return view_function(*args, **kwargs)
    return wrapped_view


def admin_required(view_function):
    """
    Like @login_required, but ALSO requires the logged-in user's role
    to be "admin" (see the users.role column in schema.sql). Used for
    the account-management actions on the Configuración page (creating
    and deleting other users) — normal users can only reach their own
    profile fields there.
    """
    @functools.wraps(view_function)
    def wrapped_view(*args, **kwargs):
        if g.user_id is None:
            return redirect(url_for("login", next=request.path))
        # g.role is the role WITHIN THE CURRENT GROUP (it's read from
        # that group's own users table) — an admin of one group has no
        # admin powers anywhere else.
        if g.role != "admin":
            return "Acceso denegado: se requieren permisos de administrador.", 403
        return view_function(*args, **kwargs)
    return wrapped_view


# ---------------------------------------------------------------------
# CSRF PROTECTION (Cross-Site Request Forgery)
# ---------------------------------------------------------------------
# Without this, some OTHER website could embed a hidden form pointing at
# one of our POST routes (e.g. "delete this user", "change my password")
# and auto-submit it — the browser would still attach our session
# cookie, since cookies are sent to whatever domain they belong to
# regardless of which page triggered the request. This app's session
# cookie is Flask's default SameSite=Lax, which already blocks most of
# that on modern browsers, but a real, checked token is the actual fix
# rather than relying only on a cookie default — especially once this
# app is reachable from the open internet (see the Phase 6 deploy goal).
#
# The approach: every session gets ONE random token, stored server-side
# in the session itself. Every template embeds that same token as a
# hidden form field (via the csrf_token() function below). Every POST
# request must send that exact token back — a page from another site
# has no way to read OUR session's token to include it, so its
# auto-submitted form gets rejected.
def ensure_csrf_token():
    """Makes sure the current session has a token, generating one the
    first time a browser shows up. Runs on EVERY request (not just
    form pages) so the token already exists by the time any page with
    a form gets rendered."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)


def validate_csrf_token():
    """Rejects any POST whose submitted csrf_token doesn't match the
    one stored in this browser's session. Runs for every route — POST
    is the only method any of our forms use, so this alone covers
    login, profile updates, user create/delete, and new-asado."""
    if request.method == "POST":
        submitted = request.form.get("csrf_token")
        if not submitted or submitted != session.get("csrf_token"):
            return "Token de seguridad inválido o expirado. Recarga la página e intenta de nuevo.", 400


app.before_request(ensure_csrf_token)
app.before_request(validate_csrf_token)


@app.context_processor
def inject_csrf_token():
    """Makes csrf_token() callable from inside any Jinja template
    (e.g. {{ csrf_token() }}) without every render_template() call
    needing to pass it explicitly."""
    return {"csrf_token": lambda: session.get("csrf_token", "")}


@app.template_filter("blank_if_none")
def blank_if_none(value):
    """Renders a NULL database value as an empty cell instead of the
    literal text "None".

    Jinja prints Python's None as "None", which is what a nullable
    column (asados.people/total_weight/latitude/longitude — all
    genuinely optional on the form) looked like in Base de Asados: a
    column of the word "None" wherever nobody had filled that field in.

    A filter rather than the shorter "{{ value or '' }}" idiom on
    purpose: "or" treats every falsy value the same, so a real,
    deliberately-entered 0 (0 kg, or latitude 0) would also vanish.
    This only ever blanks an actual None.
    """
    return "" if value is None else value


# How many unissued-but-unused form tokens one session remembers. A
# LIST, oldest dropped first, rather than a single value: someone can
# legitimately have two asado forms open (two tabs, or a back-button
# revisit), and a single-slot token would make whichever they submit
# second look like a duplicate. Eight is far more than this app's
# real usage and keeps the session cookie small.
FORM_TOKEN_HISTORY = 8


def issue_form_token():
    """
    Mints a ONE-SHOT token for a form we are about to render, and
    remembers it in the session.

    This is NOT the CSRF token and does not replace it. CSRF asks "did
    this POST come from our own site?" and deliberately reuses one
    per-session value, so it says nothing about whether a submission
    has already been processed. This asks a different question: "have
    I already acted on this exact form?" — the answer that stops a
    double-tap from creating two asados.

    Memoised on `g` so a template asking for it more than once in a
    single render gets the same token instead of burning several.
    """
    if not hasattr(g, "_form_token"):
        token = secrets.token_urlsafe(16)
        tokens = session.get("form_tokens", [])
        tokens.append(token)
        # Keep only the newest few — see FORM_TOKEN_HISTORY above.
        session["form_tokens"] = tokens[-FORM_TOKEN_HISTORY:]
        g._form_token = token
    return g._form_token


def consume_form_token():
    """
    True exactly once per issued token: the first POST that presents it.

    Any later POST carrying the same token — a double-tap, a
    double-click, an impatient second tap on a slow connection, a
    resubmitted stale page — finds it already gone and gets False. The
    caller is expected to bail out WITHOUT writing anything.

    An unrecognised token is treated the same as a used one. That
    conflates "already submitted" with "this form is older than the
    last FORM_TOKEN_HISTORY forms you opened", which is why the
    message the user sees names both possibilities instead of
    asserting a duplicate.
    """
    submitted = request.form.get("form_token")
    tokens = session.get("form_tokens", [])
    if not submitted or submitted not in tokens:
        return False
    tokens.remove(submitted)
    session["form_tokens"] = tokens
    return True


@app.context_processor
def inject_form_token():
    """Makes form_token() callable from any template, same
    "inject once, use everywhere" pattern as csrf_token() above."""
    return {"form_token": issue_form_token}

@app.context_processor
def inject_version():
    """Makes {{ version }} available in every template — same
    "inject once, use everywhere" pattern as csrf_token() above — so
    base.html's footer can show it without every single route passing
    it through render_template() by hand."""
    return {"version": VERSION}


@app.template_filter("points")
def points_filter(value):
    """{{ x | points }} -> "1,3": one decimal and a decimal comma (issue
    #34). The rule lives in profiles.format_points(), so the page and
    the tests use exactly the same one."""
    return profiles.format_points(value)


@app.template_filter("day_month")
def day_month_filter(value):
    """{{ date | day_month }} -> "14 de marzo"."""
    return profiles.day_month(value)


@app.template_filter("initials")
def initials_filter(name):
    """{{ name | initials }} -> "DN", for the round avatars."""
    return profiles.initials(name)


@app.template_filter("month_year")
def month_year_filter(value, short=False):
    """{{ date | month_year }} -> "marzo 2025" ("mar 2025" with short=True)."""
    return profiles.month_year(value, short)


@app.context_processor
def inject_profile_url():
    """profile_url(member_id) in every template: the address of
    someone's profile (issue #34). Your own is /perfil, anyone else's
    /perfil/<id>. That way a link to your own name never goes through a
    redirect, and ONE place decides how the URL is built."""
    def profile_url(member_id):
        if member_id == g.get("user_id"):
            return url_for("own_profile")
        return url_for("member_profile", member_id=member_id)
    return {"profile_url": profile_url}


@app.context_processor
def inject_user_color():
    """Makes user_color(user_id) callable from any template — e.g.
    {{ user_color(row.user_id) }} — same "inject once, use everywhere"
    pattern as csrf_token()/version above. This is what lets
    resumen.html and index.html both show the same per-user color
    swatch without app.py needing to pre-compute a "color" key into
    every query result those two (and any future) routes build."""
    return {"user_color": get_user_color}


@app.context_processor
def inject_fotos():
    """Photos for templates (issue #28):
      fotos_enabled           -> False when this machine has no
                                 cloudinary.txt: templates then hide
                                 every photo control, and the rest of
                                 the app works exactly as before
      foto_url(public_id, size) -> the photo's address at one of
                                 fotos.SIZES ("thumb", "strip", "full")
      max_fotos               -> fotos.MAX_FOTOS_POR_ASADO, so the page
                                 and the server enforce the same number
    The config is read once per request that renders a template - a
    tiny file, and it means changing cloudinary.txt needs no restart."""
    config = fotos.load_config()
    return {
        "fotos_enabled": config is not None,
        "foto_url": (lambda public_id, size: fotos.foto_url(config, public_id, size)) if config else None,
        "max_fotos": fotos.MAX_FOTOS_POR_ASADO,
    }


@app.context_processor
def inject_asado_estado():
    """Planned / Por confirmar / Confirmado for templates (issue #17):
      asado_estado(status, date) -> "planificado" | "por_confirmar" | "confirmado"
      estado_labels[...]         -> the Spanish label for each
      today_iso                  -> the group's date, 'YYYY-MM-DD', which
                                    the asado form's JavaScript compares
                                    the typed date against
    The logic lives in asado_record.estado(), so every page labels an
    asado the same way. Same "inject once, use everywhere" pattern as
    user_color() above."""
    return {
        "asado_estado": asado_record.estado,
        "estado_labels": asado_record.ESTADO_LABELS,
        "today_iso": asado_record.today().isoformat(),
    }


@app.before_request
def load_logged_in_user():
    """
    Runs before EVERY request. If the session says someone is logged
    in, we look up their username/name/role here once and stash it on
    Flask's 'g' object — so every template can display "logged in as
    ___" (and check admin-only UI) without each route having to
    re-fetch it individually.
    """
    #
    # Since v2.0 this is also where the request's GROUP is decided, in
    # three steps — and if any step comes up empty, the request is
    # simply treated as "not logged in" (login_required then sends it
    # to /login):
    #   1. session["account_id"] -> the login, in accounts.db
    #   2. that account's membership -> which group, and which member
    #      row inside that group's file (accounts.resolve_membership —
    #      the one place "which group?" is answered)
    #   3. the member row in the group's own users table -> the display
    #      name and the role, both PER GROUP
    #
    # What ends up on g:
    #   g.account_id  the login (accounts.id) — only for password changes
    #   g.user_id     the MEMBER id inside the current group (users.id).
    #                 This is what every route means by "the logged-in
    #                 user": it's what participations, the activity log
    #                 and locations point at. (Before v2.0 routes read
    #                 this from session["user_id"]; the session now only
    #                 ever holds the account id.)
    #   g.username    the login username
    #   g.name/g.role display name and role within this group
    #   g.group       the group itself (id, slug, name) — via current_group()
    #   g.staff       STAFF only (accounts.is_staff, the backoffice): a
    #                 small dict {"account_id", "username"}, else None.
    #                 Set right after step 1, BEFORE the group steps, on
    #                 purpose: a staff account may belong to no group at
    #                 all and still has to reach the backoffice. It is
    #                 kept apart from g.username/g.user_id, which every
    #                 group page reads as "logged in to a group".
    g.account_id = g.user_id = g.username = g.name = g.role = None
    g.group = None
    g.staff = None

    account_id = session.get("account_id")
    if account_id is None:
        return

    accounts_db = get_accounts_db()
    account = accounts_db.execute(
        "SELECT id, username, is_staff FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    if account is None:
        return  # account deleted since this cookie was issued
    if account["is_staff"]:
        g.staff = {"account_id": account["id"], "username": account["username"]}

    group, member_id = resolve_membership(accounts_db, account["id"])
    if group is None:
        return  # account exists but isn't in any group (any more)

    use_group(group)
    member = get_db().execute(
        "SELECT id, name, role FROM users WHERE id = ?", (member_id,)
    ).fetchone()
    if member is None:
        # The membership points at a member row that isn't in the
        # group's file — e.g. a group database restored from an older
        # backup. Treat as "no group" rather than guessing: never let a
        # stale link resolve to whoever now happens to hold that id.
        g.group = None
        return

    g.account_id = account["id"]
    g.user_id = member["id"]
    g.username = account["username"]
    g.name = member["name"]
    g.role = member["role"]


def is_safe_next_url(url):
    """
    True only for a path on this same site, like "/resumen".

    The checks, and why each one is needed:
      * must start with "/" — rules out "https://evil.example";
      * must NOT start with "//" — browsers read "//evil.example" as
        "same scheme, OTHER site";
      * must NOT start with "/\\" — some browsers treat a backslash as
        a slash, making "/\\evil.example" the same trick;
      * urlparse() must see no scheme and no host — a final backstop
        for anything the prefix checks didn't anticipate.
    login_required() only ever produces plain paths (request.path), so
    none of this ever rejects a real "send me back where I was".
    """
    if not url or not url.startswith("/") or url.startswith("//") or url.startswith("/\\"):
        return False
    parsed = urlparse(url)
    return not parsed.scheme and not parsed.netloc


@app.route("/login", methods=["GET", "POST"])
def login():
    """
    LOGIN PAGE.
    GET  -> show the login form.
    POST -> check the submitted username/password against the database.
    """
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        # Logins live in accounts.db (one login page for every group);
        # the username lookup there is case-insensitive.
        accounts_db = get_accounts_db()
        account = find_account_by_username(accounts_db, username)

        # check_password_hash() re-hashes the SUBMITTED password using
        # the same method, and compares it to the STORED hash. It
        # returns True only if they match — we never decrypt or see
        # the original stored password, because it was never stored.
        if account is not None and check_password_hash(account["password_hash"], password):
            # A correct password isn't enough on its own any more: the
            # account also has to be in a group, or there's nothing to
            # show it. Say so plainly instead of logging them in to a
            # redirect loop. (Only reachable with the RIGHT password, so
            # it reveals nothing to someone guessing.)
            group, _member_id = resolve_membership(accounts_db, account["id"])
            if group is None and account["is_staff"]:
                # A STAFF account with no group (a developer's
                # backoffice-only login): log in, straight to the
                # backoffice - there's no group site to show it.
                session.clear()
                session["account_id"] = account["id"]
                return redirect(url_for("backoffice.inicio"))
            if group is None:
                return render_template(
                    "login.html",
                    error="Tu cuenta todavía no pertenece a ningún grupo. Habla con un administrador.",
                )

            # session is a special Flask dictionary that persists
            # across requests for one browser, via a signed cookie.
            # Storing just the ACCOUNT's id here (not their password!)
            # is standard practice — it's like a coat-check ticket, not
            # the coat itself. The group is deliberately NOT stored in
            # the session: it's looked up fresh on every request (see
            # load_logged_in_user()), so removing someone from a group
            # takes effect on their very next click, not whenever their
            # cookie happens to expire.
            #
            # The key changed from "user_id" (before v2.0) to
            # "account_id" on purpose: a cookie issued by the old version
            # carries no account_id, so it's simply treated as logged
            # out, and everyone logs in once after the upgrade.
            session.clear()
            session["account_id"] = account["id"]

            # If login_required redirected them here with a "next"
            # parameter, send them back to whatever page they wanted.
            # Otherwise, default to the home page.
            #
            # ONLY if it's a page on THIS site (is_safe_next_url). Before
            # v2.0 any ?next= value was followed, so a link like
            # /login?next=https://evil.example would log someone in for
            # real and then bounce them straight to a look-alike page —
            # a classic "open redirect", and a convincing phishing setup
            # since the victim just saw our genuine login page.
            next_url = request.args.get("next")
            if not is_safe_next_url(next_url):
                next_url = url_for("index")
            return redirect(next_url)

        # Wrong username or password: show the form again with an error.
        return render_template("login.html", error="Usuario o contraseña incorrectos.")

    # Already logged in as a staff account with no group: the login page
    # would only loop (every group page sends them back here), so go to
    # the one place this login can use.
    if g.staff and g.user_id is None:
        return redirect(url_for("backoffice.inicio"))
    return render_template("login.html", error=None)


@app.route("/logout")
def logout():
    """Clears the session (logs the user out) and returns to login."""
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------
# CONFIGURACIÓN (profile settings + admin user management)
# ---------------------------------------------------------------------
# Every logged-in user can change their own name/password here. Admins
# (users.role == "admin") additionally see a user-management panel to
# create or delete accounts, replacing the terminal-only create_user.py
# script for day-to-day use (that script remains the way to create the
# very first admin account, since this page requires being logged in
# already).
#
# "Success"/"error" feedback is passed back as query-string params after
# a redirect (?success=...&error=...), the same lightweight pattern used
# by login.html's error message — no flash-message system needed yet.

@app.route("/config")
@login_required
def config_page():
    db = get_db()
    users = None
    if g.role == "admin":
        # Only fetch the full user list when it'll actually be shown —
        # normal users only ever see their own profile fields.
        users = db.execute(
            "SELECT id, username, name, role FROM users ORDER BY username"
        ).fetchall()

    return render_template(
        "config.html",
        users=users,
        success=request.args.get("success"),
        error=request.args.get("error"),
    )


@app.route("/config/profile", methods=["POST"])
@login_required
def update_profile():
    """Lets ANY logged-in user change their own display name and,
    optionally, their password (leaving the password field blank keeps
    the current one)."""
    db = get_db()
    name = request.form.get("name", "").strip()
    new_password = request.form.get("new_password", "")

    if not name:
        return redirect(url_for("config_page", error="El nombre no puede estar vacío."))

    # The display name is PER GROUP (it lives in this group's own users
    # table); the password belongs to the LOGIN, so it goes to
    # accounts.db — and changes it for every group the account is in.
    db.execute("UPDATE users SET name = ? WHERE id = ?", (name, g.user_id))
    db.commit()
    if new_password:
        accounts_db = get_accounts_db()
        accounts_db.execute(
            "UPDATE accounts SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_password), g.account_id),
        )
        accounts_db.commit()

    return redirect(url_for("config_page", success="Perfil actualizado."))


@app.route("/config/users/create", methods=["POST"])
@admin_required
def create_user_route():
    """Admin-only: create a new account without needing terminal access
    to create_user.py. The new person joins THIS admin's group (the
    current group) — a group admin can't create members anywhere else."""
    db = get_db()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    name = request.form.get("name", "").strip()
    role = request.form.get("role", "normal")

    if not username or not password or not name:
        return redirect(url_for("config_page", error="Usuario, contraseña y nombre son obligatorios."))
    if role not in ("admin", "normal"):
        role = "normal"

    try:
        # Login (accounts.db) + member row (this group's file) +
        # membership, with the cross-file undo logic — see
        # accounts.create_member_account().
        create_member_account(
            get_accounts_db(), db, current_group()["id"],
            username, generate_password_hash(password), name, role,
        )
    except sqlite3.IntegrityError:
        # Usernames are unique across the WHOLE site (one login page for
        # every group), so this can fire for a name taken in another
        # group too. The message deliberately doesn't say which.
        return redirect(url_for("config_page", error=f"El usuario '{username}' ya existe."))

    return redirect(url_for("config_page", success=f"Usuario '{username}' creado."))


@app.route("/config/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user_route(user_id):
    """Admin-only: remove an account. Blocked in two cases to avoid
    footguns: deleting yourself (would lock you out with no other admin
    action possible from the UI), and deleting someone who already has
    asado participations recorded (schema.sql has no ON DELETE CASCADE,
    so those rows would silently become orphaned and vanish from that
    asado's participant list instead of erroring)."""
    db = get_db()

    if user_id == g.user_id:
        return redirect(url_for("config_page", error="No puedes eliminar tu propia cuenta."))

    has_participations = db.execute(
        "SELECT 1 FROM participations WHERE user_id = ? LIMIT 1", (user_id,)
    ).fetchone()
    if has_participations:
        return redirect(url_for(
            "config_page",
            error="No se puede eliminar: este usuario tiene asados registrados.",
        ))

    # user_id is a member id in THIS group's file, so an admin can only
    # ever delete members of their own group — an id belonging to
    # another group simply isn't in this file. Unknown ids are a no-op.
    # Removes the member row, the membership, and the login itself if
    # it isn't in any other group (accounts.delete_member_account()).
    delete_member_account(get_accounts_db(), db, current_group()["id"], user_id)
    return redirect(url_for("config_page", success="Usuario eliminado."))


# ---------------------------------------------------------------------
# UBICACIONES (reusable pool of saved locations)
# ---------------------------------------------------------------------
# See CLAUDE.md's "Recurring locations" section for the full reasoning.
# Any logged-in user can add a new saved location or fix a typo in an
# existing one (same open-editing philosophy as asados themselves);
# only an admin can delete one — same asymmetry as delete_asado, for
# the same reason (this removes a resource other people may be relying
# on). Deliberately NOT linked to `asados` via a foreign key: this pool
# only ever PREFILLS the normal location/latitude/longitude fields at
# save time, so editing/deleting a saved location here never
# retroactively touches any asado that already used it.

@app.route("/ubicaciones")
@login_required
def locations_page():
    db = get_db()
    locations = db.execute(
        """
        SELECT locations.*, users.name AS created_by_name
        FROM locations
        LEFT JOIN users ON locations.created_by = users.id
        ORDER BY locations.name
        """
    ).fetchall()
    return render_template(
        "ubicaciones.html",
        locations=locations,
        success=request.args.get("success"),
        error=request.args.get("error"),
    )


@app.route("/ubicaciones/create", methods=["POST"])
@login_required
def create_location():
    """Manual "add a saved location" form on /ubicaciones itself. The
    MORE common way a location gets added is opportunistically, via the
    "Guardar esta ubicación" checkbox on the asado form (see
    asado_record.maybe_save_location()) — this route exists so the pool can
    also be built up directly, without needing to create/edit an asado
    first."""
    db = get_db()
    name = request.form.get("name", "").strip()
    address = request.form.get("address", "").strip()
    latitude = parse_decimal(request.form.get("latitude"))
    longitude = parse_decimal(request.form.get("longitude"))

    # Name, address, AND coordinates are all mandatory here — unlike
    # the asado form's own (optional) location, a saved location with a
    # missing address or no real coordinates would be useless as a
    # future quick-fill. locations.* is NOT NULL at the DB level too
    # (see schema.sql); this is the friendly, form-level check that
    # runs first, same "form-required = DB NOT NULL" pattern asados
    # already uses for its own required fields.
    if not name:
        return redirect(url_for("locations_page", error="El nombre no puede estar vacío."))
    if not address:
        return redirect(url_for("locations_page", error="La dirección no puede estar vacía."))
    if latitude is None or longitude is None:
        return redirect(url_for(
            "locations_page",
            error="Selecciona una sugerencia o un punto en el mapa para fijar las coordenadas.",
        ))

    existing = db.execute("SELECT 1 FROM locations WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
    if existing:
        return redirect(url_for("locations_page", error=f"Ya existe una ubicación llamada '{name}'."))

    db.execute(
        "INSERT INTO locations (name, address, latitude, longitude, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (name, address, latitude, longitude, g.user_id, now_timestamp()),
    )
    db.commit()
    return redirect(url_for("locations_page", success=f"Ubicación '{name}' guardada."))


@app.route("/ubicaciones/<int:location_id>/edit", methods=["POST"])
@login_required
def edit_location(location_id):
    """Any logged-in user may edit any saved location — e.g. fixing a
    typo'd address — same open-editing rule asados themselves use."""
    db = get_db()
    location = db.execute("SELECT id FROM locations WHERE id = ?", (location_id,)).fetchone()
    if location is None:
        return "Ubicación no encontrada.", 404

    name = request.form.get("name", "").strip()
    address = request.form.get("address", "").strip()
    latitude = parse_decimal(request.form.get("latitude"))
    longitude = parse_decimal(request.form.get("longitude"))

    # Same mandatory checks as create_location() above.
    if not name:
        return redirect(url_for("locations_page", error="El nombre no puede estar vacío."))
    if not address:
        return redirect(url_for("locations_page", error="La dirección no puede estar vacía."))
    if latitude is None or longitude is None:
        return redirect(url_for("locations_page", error="La latitud y longitud son obligatorias."))

    duplicate = db.execute(
        "SELECT 1 FROM locations WHERE LOWER(name) = LOWER(?) AND id != ?", (name, location_id)
    ).fetchone()
    if duplicate:
        return redirect(url_for("locations_page", error=f"Ya existe otra ubicación llamada '{name}'."))

    db.execute(
        "UPDATE locations SET name = ?, address = ?, latitude = ?, longitude = ? WHERE id = ?",
        (name, address, latitude, longitude, location_id),
    )
    db.commit()
    return redirect(url_for("locations_page", success="Ubicación actualizada."))


@app.route("/ubicaciones/<int:location_id>/delete", methods=["POST"])
@admin_required
def delete_location(location_id):
    """Admin-only — see the module-level comment above for why this one
    action (unlike add/edit) is restricted."""
    db = get_db()
    db.execute("DELETE FROM locations WHERE id = ?", (location_id,))
    db.commit()
    return redirect(url_for("locations_page", success="Ubicación eliminada."))


def asado_form_context(db, ya_tenia=None):
    """
    The dropdown options + weights (for the live points preview) +
    registered users needed to render templates/_asado_form.html — the
    shared create/edit form used by both new_asado() and view_asado().
    Built in exactly one place so the two routes can never end up
    offering different dropdown options or a different WEIGHTS object
    to their JavaScript.

    The options and weights come from the backoffice's settings
    (current_puntos()). Dropdowns offer only ACTIVE options - plus, when
    EDITING, any RETIRED option that asado already has (`ya_tenia`:
    {variable: names}), so the form can show what's stored and save it
    unchanged. Those are listed in `opciones_retiradas` for the template
    to mark "(retirado)". The server enforces the same rule
    (asado_record._validate()).
    """
    puntos = current_puntos()
    ya_tenia = ya_tenia or {}

    def opciones(variable):
        return [c.nombre for c in puntos.opciones(variable, ya_tenia.get(variable, ()))]

    return {
        "tipo_carne_options": opciones("carne"),
        "coccion_options": opciones("coccion"),
        "superficie_options": opciones("superficie"),
        "local_options": opciones("local"),
        "rol_options": opciones("rol"),
        "opciones_retiradas": {c.nombre for c in puntos.categorias if not c.activa},
        "weights": {
            "tipo_carne": puntos.pesos("carne"),
            "coccion": puntos.pesos("coccion"),
            "superficie": puntos.pesos("superficie"),
            "local": puntos.pesos("local"),
            "rol": puntos.pesos("rol"),
            "formula": FORMULA,  # the literal formula text, read directly by the JS preview
            "labels": VARIABLE_LABELS,  # human-readable names for the formula's variables
        },
        # --- Cortes (descriptive only — see config.py's NON-SCORING
        # banner and schema.sql's asado_cortes table) ---------------
        # Deliberately NOT folded into the "weights" dict above.
        # That dict reaches the browser as WEIGHTS, and
        # updateTipoCarneHints() indexes straight into
        # WEIGHTS.tipo_carne to print a number — putting a non-numeric
        # list in there would surface as "undefined" in a weight hint.
        # More importantly, "weights" means "things that score", and
        # none of these do; keeping them out of it is the same
        # separation config.py and schema.sql already make.
        "cortes_options": cortes_alfabeticos(),
        # slug -> display name, the reverse of cortes_options. The cow
        # diagram's per-region <title> reads from this, so renaming a
        # cut in config.py updates the drawing's tooltips with no
        # rebuild of the generated partial (see build_cow_partial.py).
        # Built here rather than in config.py because it's a view
        # concern, and skips the None entries since a cut with no
        # region has nothing on the diagram to label.
        "cortes_nombres": {slug: nombre for nombre, slug in CORTES_VACUNO.items() if slug},
        "categorias_con_despiece": puntos.categorias_con_despiece,
        "iconos_tipo_carne": puntos.iconos_tipo_carne,
        # All registered users, for the participant dropdowns —
        # participants must be existing accounts, selected by id, not
        # free-typed names. Ordered/displayed by "name" (the friendly
        # display name), matching how every other page identifies a user.
        "registered_users": db.execute("SELECT id, username, name FROM users ORDER BY name").fetchall(),
        # For the "Ubicación guardada" quick-fill dropdown — see
        # CLAUDE.md's "Recurring locations" section. Purely a prefill
        # convenience: picking one just fills in the same location/
        # latitude/longitude fields you'd otherwise type/map-pick
        # yourself, nothing here is a live link back to this table.
        "saved_locations": db.execute(
            "SELECT id, name, address, latitude, longitude FROM locations ORDER BY name"
        ).fetchall(),
    }


# maybe_save_location() (the asado form's "Guardar esta ubicación"
# checkbox) lives in asado_record.py since 2.1.0.

def build_group_summary(db):
    """
    "Resumen del Grupo" — the compact, friendly strip of cards at the
    TOP of the home page, one per participant, showing who's playing
    and their all-time totals — deliberately NOT another standings
    table: no per-category weight breakdown, no sortable columns, none
    of Resumen's own density. This answers "who's around and roughly
    how are they doing," not "exactly how did they get there" — that's
    what clicking into Resumen (or now, a user's own profile) is for.

    ALL-TIME and completely independent of the home page's own filters
    (?date_from=/?year=/?month=/?user_id=) — same reasoning as
    Resumen's chart: a summary that changes shape every time someone
    narrows the asado list below it would be a worse "who's in this
    group" snapshot, not a better one. Sorted by total points
    descending, same default as Resumen's own table.

    CONFIRMED asados only (issue #17): a planned asado earns nothing yet.
    """
    participants = db.execute(
        f"""
        SELECT users.id AS user_id, users.name AS name,
               COUNT(participations.id) AS participations_count,
               SUM(participations.points) AS total_points
        FROM participations
        JOIN users ON users.id = participations.user_id
        JOIN asados ON asados.id = participations.asado_id
        WHERE {ONLY_CONFIRMED}
        GROUP BY users.id, users.name
        ORDER BY total_points DESC
        """
    ).fetchall()

    # Confirmed only, like everything else in this summary: "N asados
    # since YYYY" means asados that actually happened.
    total_asados = db.execute(f"SELECT COUNT(*) FROM asados WHERE {ONLY_CONFIRMED}").fetchone()[0]
    earliest_date = db.execute(f"SELECT MIN(date) FROM asados WHERE {ONLY_CONFIRMED}").fetchone()[0]

    return {
        "participants": participants,
        "total_asados": total_asados,
        "earliest_date": earliest_date,
    }


# ---------------------------------------------------------------------
# THE HOME PAGE'S CALENDAR (issue #5)
# ---------------------------------------------------------------------
MESES_NOMBRES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
                 "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
# Monday first: the week starts on Monday in Chile (and in Spanish-
# speaking calendars generally), not on Sunday like a US calendar.
DIAS_SEMANA = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MES_PATTERN = re.compile(r"^(\d{4})-(\d{2})$")


def parse_mes(value):
    """
    The calendar's ?mes=YYYY-MM -> (year, month), or the CURRENT month
    (the group's date, asado_record.today()) for anything missing or
    malformed. Never raises: a hand-edited or stale link should just
    show this month, not an error page. Years are kept to 1900-9998 so
    "next month" can always be built (date() tops out at year 9999).
    """
    match = MES_PATTERN.match(value or "")
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if 1900 <= year <= 9998 and 1 <= month <= 12:
            return year, month
    today = asado_record.today()
    return today.year, today.month


def build_calendar(db, mes):
    """
    The month grid for the home page's calendar: a list of WEEKS, each
    a list of 7 DAYS (Monday first), plus the month's own asados again
    as a flat list for the phone layout.

    Each day: {"date": "2026-11-14", "day": 14, "in_month": True/False,
    "is_today": bool, "asados": [{"id", "nombre", "estado",
    "participants": [{"user_id", "name"}]}]}.

    `participants` feeds the small colour dots under each asado (one
    per person, in their user_color()), so a glance at the month shows
    who has been to what, and how long since someone's last asado.

    The grid starts on the Monday on or before the 1st and ends on the
    Sunday on or after the last day, so it has 4-6 rows and the days
    around the month are shown too (dimmed in the template). Asados ON
    those neighbouring days are shown as well - an asado on Sunday the
    1st of next month still belongs in this week's row.

    ONE query for the whole visible range, not one per day (the 1.7.4
    audit's lesson from index(): queries in a loop add up fast on the
    page you land on after every save). `estado` comes from
    asado_record.estado(), the same Planificado / Por confirmar /
    Confirmado label every other page uses (issue #17).

    INDEPENDENT of the list's filters below it, by design: the month
    shown is chosen only by ?mes= (decided with the user, #5).
    """
    year, month = mes
    weeks_of_dates = pycalendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    first_shown, last_shown = weeks_of_dates[0][0], weeks_of_dates[-1][-1]

    rows = db.execute(
        "SELECT id, nombre, date, status FROM asados WHERE date BETWEEN ? AND ? ORDER BY date, id",
        (first_shown.isoformat(), last_shown.isoformat()),
    ).fetchall()

    # Everyone at each of those asados, in ONE more query (not one per
    # asado) - same batching as index(). The IN (...) placeholders are
    # built from how many ids the query above returned, never from
    # anything submitted.
    participants = collections.defaultdict(list)
    asado_ids = [r["id"] for r in rows]
    if asado_ids:
        for p in db.execute(
            f"""SELECT participations.asado_id AS asado_id, users.id AS user_id, users.name AS name
                FROM participations JOIN users ON users.id = participations.user_id
                WHERE participations.asado_id IN ({",".join("?" * len(asado_ids))})
                ORDER BY participations.id""",
            asado_ids,
        ):
            participants[p["asado_id"]].append({"user_id": p["user_id"], "name": p["name"]})

    by_date = collections.defaultdict(list)
    for row in rows:
        by_date[row["date"]].append({
            "id": row["id"],
            "nombre": row["nombre"],
            "estado": asado_record.estado(row["status"], row["date"]),
            "participants": participants[row["id"]],
        })

    today = asado_record.today()
    weeks = [
        [
            {
                "date": d.isoformat(),
                "day": d.day,
                "in_month": d.month == month,
                "is_today": d == today,
                "asados": by_date.get(d.isoformat(), []),
            }
            for d in week
        ]
        for week in weeks_of_dates
    ]

    # The phone layout: only THIS month's asados, in date order, each
    # with a short "Sáb 14" label.
    agenda = []
    for week in weeks:
        for i, day in enumerate(week):
            if day["in_month"]:
                for a in day["asados"]:
                    agenda.append({**a, "date": day["date"], "label": f"{DIAS_SEMANA[i]} {day['day']}"})

    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return {
        "mes": f"{year:04d}-{month:02d}",
        "title": f"{MESES_NOMBRES[month - 1]} {year}",
        # Month and year shown (and browsed) SEPARATELY - the user asked
        # for a year control of its own, so going back a year is one
        # click instead of twelve.
        "month_name": MESES_NOMBRES[month - 1],
        "year": year,
        "is_current_month": (year, month) == (today.year, today.month),
        "prev_mes": f"{prev_year:04d}-{prev_month:02d}",
        "next_mes": f"{next_year:04d}-{next_month:02d}",
        # The same month, a year earlier / later. (From year 1900 or 9998
        # these point outside what parse_mes() accepts, which then just
        # shows the current month - harmless at the edges of time.)
        "prev_year_mes": f"{year - 1:04d}-{month:02d}",
        "next_year_mes": f"{year + 1:04d}-{month:02d}",
        "dias_semana": DIAS_SEMANA,
        "weeks": weeks,
        "agenda": agenda,
    }


# ---------------------------------------------------------------------
# ROUTES
# ---------------------------------------------------------------------

@app.route("/")
@login_required
def index():
    """
    HOME PAGE: lists every asado, most recent first, along with a quick
    summary (who participated and how many points they got).

    Supports several OPTIONAL filters, read from the URL's query string
    (?date_from=...&date_to=...&year=...&month=...&user_id=3) rather
    than form-submitted POST data — this keeps the filtered view a
    normal, bookmarkable/shareable GET URL, and lets the
    <select>/<input> fields below auto-submit their own form on change
    (see index.html) without any JavaScript fetch() calls.

    date_from/date_to are an inclusive RANGE (either end optional) —
    NOT the same thing as year/month, which match on a PART of the
    date via SQLite's strftime() regardless of the rest of it. That
    means year and month combine independently: year alone -> every
    asado in that year; month alone -> every asado that ever happened
    in that calendar month, across ALL years (e.g. "every December we've
    ever had"); both together -> that specific month of that year. All
    active filters AND together, same as date_from/date_to/user_id do.

    Also PAGINATED (?page=2), INDEX_PAGE_SIZE asados at a time, so a
    group with years of history doesn't render hundreds of cards on one
    page. Pagination is computed AFTER filtering, so "page 2" always
    means "the second page of whatever the current filters matched."
    """
    db = get_db()

    date_from_filter = request.args.get("date_from", "").strip()
    date_to_filter = request.args.get("date_to", "").strip()
    year_filter = request.args.get("year", "").strip()
    month_filter = request.args.get("month", "").strip()
    user_filter = request.args.get("user_id", "").strip()
    page = parse_page_number(request.args.get("page"))
    # The calendar's month (#5). Only ever passed back out through
    # parse_mes()'s normalised "YYYY-MM", never echoed raw.
    calendar_data = build_calendar(db, parse_mes(request.args.get("mes")))
    # Was a month asked for explicitly? Only then do the list's links
    # (filters, pagination) carry ?mes= along - otherwise their URLs
    # stay exactly as they were before the calendar existed.
    selected_mes = calendar_data["mes"] if request.args.get("mes") else ""

    # Built up conditionally: a plain "FROM asados" when no filters are
    # set, or narrowed down as needed. Filtering by participant requires
    # joining through participations — DISTINCT (below) avoids listing
    # the same asado twice if it somehow matched more than once.
    from_clause = "FROM asados"
    conditions = []
    params = []

    if user_filter:
        from_clause += " JOIN participations ON participations.asado_id = asados.id"
        conditions.append("participations.user_id = ?")
        params.append(user_filter)

    if date_from_filter:
        conditions.append("asados.date >= ?")
        params.append(date_from_filter)

    if date_to_filter:
        conditions.append("asados.date <= ?")
        params.append(date_to_filter)

    if year_filter:
        conditions.append("strftime('%Y', asados.date) = ?")
        params.append(year_filter)

    if month_filter:
        conditions.append("strftime('%m', asados.date) = ?")
        params.append(month_filter)

    where_clause = (" WHERE " + " AND ".join(conditions)) if conditions else ""

    # Count how many asados match the filters BEFORE paginating, so we
    # know how many pages there are (and can clamp an out-of-range
    # ?page= back onto the last real page instead of showing a blank one).
    total_count = db.execute(
        f"SELECT COUNT(DISTINCT asados.id) {from_clause}{where_clause}", params
    ).fetchone()[0]
    total_pages = max(1, -(-total_count // INDEX_PAGE_SIZE))  # ceiling division
    page = min(page, total_pages)
    offset = (page - 1) * INDEX_PAGE_SIZE

    asados = db.execute(
        f"SELECT DISTINCT asados.* {from_clause}{where_clause} "
        "ORDER BY asados.date DESC LIMIT ? OFFSET ?",
        params + [INDEX_PAGE_SIZE, offset],
    ).fetchall()

    # Participants and Tipo de Carne for the WHOLE PAGE in two queries,
    # not two per asado.
    #
    # This used to run one pair of queries inside the loop below, with a
    # comment saying it was fine for Phase 1 and could be optimised
    # later. The v1.7.3 audit measured "later": 68 queries to render one
    # page of 30 asados. That's ~4ms locally and invisible, but this is
    # the heaviest page in the app AND the page you land on right after
    # saving an asado — so its latency is exactly what a user
    # experiences as "did that work?" right before they tap submit a
    # second time. Which is the bug that prompted the audit.
    #
    # Both queries fetch by `asado_id IN (...)` over just this page's
    # ids and are then grouped in Python. The placeholders are built
    # from len(asado_ids), never from any submitted value — the ids come
    # from the query above, not from the request.
    asado_ids = [row["id"] for row in asados]
    participants_by_asado = collections.defaultdict(list)
    tipos_by_asado = collections.defaultdict(list)
    portada_by_asado = {}   # asado id -> (Portada's public_id, photo count), issue #28

    if asado_ids:
        placeholders = ",".join("?" * len(asado_ids))
        # ORDER BY participations.id keeps each asado's participants in
        # the same order the per-asado query produced (SQLite returned
        # them in rowid order there), so the cards don't reshuffle.
        for row in db.execute(
            f"""
            SELECT participations.asado_id AS asado_id,
                   users.id AS user_id, users.name,
                   participations.rol, participations.points
            FROM participations
            JOIN users ON participations.user_id = users.id
            WHERE participations.asado_id IN ({placeholders})
            ORDER BY participations.id
            """,
            asado_ids,
        ):
            participants_by_asado[row["asado_id"]].append(row)

        for row in db.execute(
            f"""
            SELECT asado_id, tipo_carne FROM asado_tipo_carne
            WHERE asado_id IN ({placeholders}) ORDER BY id
            """,
            asado_ids,
        ):
            tipos_by_asado[row["asado_id"]].append(row["tipo_carne"])

        # Each card's Portada (the FIRST photo added - lowest id, see
        # GLOSSARY.md) and how many photos it has, for the whole page in
        # one query, same reasoning as the two above. The inner query
        # finds each asado's first id and count; the join fetches that
        # photo's public_id.
        for row in db.execute(
            f"""
            SELECT asado_fotos.asado_id, asado_fotos.public_id, firsts.total
            FROM asado_fotos
            JOIN (SELECT asado_id, MIN(id) AS first_id, COUNT(*) AS total
                  FROM asado_fotos WHERE asado_id IN ({placeholders})
                  GROUP BY asado_id) AS firsts
              ON asado_fotos.id = firsts.first_id
            """,
            asado_ids,
        ):
            portada_by_asado[row["asado_id"]] = (row["public_id"], row["total"])

    asados_with_participants = [
        {
            "asado": asado,
            "participants": participants_by_asado[asado["id"]],
            # An asado can have more than one Tipo de Carne (minimum
            # one) — joined into one "Cordero; Pollo" string for the
            # card, same "; " separator as Base de Asados/CSV.
            "tipos_carne": "; ".join(tipos_by_asado[asado["id"]]),
            # (public_id, count) or None - the card shows a thumbnail
            # only when there is one (and photos are switched on).
            "portada": portada_by_asado.get(asado["id"]),
        }
        for asado in asados
    ]

    # For the "Usuario" filter dropdown.
    registered_users = db.execute("SELECT id, username, name FROM users ORDER BY name").fetchall()

    # Planned asados whose date has arrived and that nobody has confirmed
    # yet (issue #17). Listed at the top of the page, independent of the
    # filters, so an asado can't sit at zero points forever unnoticed -
    # nothing confirms or deletes one automatically.
    por_confirmar = db.execute(
        "SELECT id, nombre, date FROM asados WHERE status = ? AND date <= ? ORDER BY date",
        (asado_record.PLANIFICADO, asado_record.today().isoformat()),
    ).fetchall()

    # For the "Año" filter dropdown — only years that actually have at
    # least one asado, newest first, rather than hardcoding a range.
    available_years = [
        row["year"] for row in db.execute(
            "SELECT DISTINCT strftime('%Y', date) AS year FROM asados ORDER BY year DESC"
        ).fetchall()
    ]

    # The Wrapped banner (issue #39): only while a Wrapped window is open
    # AND the group has enough asados in it; None otherwise, and the
    # template then renders nothing at all. See wrapped.banner().
    wrapped_today, wrapped_simulated = wrapped.effective_today()
    wrapped_banner = wrapped.banner(db, wrapped.current_window(wrapped_today), wrapped_today)

    return render_template(
        "index.html",
        wrapped_banner=wrapped_banner,
        wrapped_simulated=wrapped_today.isoformat() if wrapped_simulated else None,
        asados=asados_with_participants,
        registered_users=registered_users,
        available_years=available_years,
        # See build_group_summary()'s own docstring for why this is
        # ALWAYS the full, unfiltered history — independent of every
        # filter below it, deliberately.
        group_summary=build_group_summary(db),
        por_confirmar=por_confirmar,
        calendar=calendar_data,
        selected_mes=selected_mes,
        meses=MESES,
        selected_date_from=date_from_filter,
        selected_date_to=date_to_filter,
        selected_year=year_filter,
        selected_month=month_filter,
        selected_user_id=user_filter,
        page=page,
        total_pages=total_pages,
        # Only actually populated when redirected here after deleting
        # an asado (see delete_asado) — same lightweight ?success=/
        # ?error= pattern used by config.html and base_asados.html.
        success=request.args.get("success"),
        error=request.args.get("error"),
        # A neutral notice - neither a success nor an error. Used by
        # /wrapped outside its window ("El Wrapped vuelve el ...").
        # Printed through Jinja's autoescaping like the two above.
        info=request.args.get("info"),
    )


@app.route("/wrapped")
@login_required
def wrapped_page():
    """
    "Brasa Wrapped" (issue #39): the group's half year (June) or year
    (December) as full-screen cards, then the logged-in member's own.
    Everything is CALCULATED in wrapped.py (live, no table); this route
    only decides whether there's a Wrapped today and renders it.

    Outside the 30-day window there's nothing to show, so it sends the
    member home with a notice saying when it's back - never an error
    page. ?s=N opens on card N and ?quieto=1 turns the animations off
    (for testing and screenshots); neither changes any number.
    """
    today, simulated = wrapped.effective_today()
    window = wrapped.current_window(today)
    if window is None:
        message = f"El Wrapped vuelve el {wrapped.fmt_day(wrapped.next_opening(today))}."
        if simulated:
            message += f" (Fecha simulada: {today.isoformat()})"
        return redirect(url_for("index", info=message))

    group = current_group()
    deck = wrapped.build(get_db(), window, today, g.user_id, g.name, group["slug"], group["name"])

    # ?s= is 1-based and clamped to the cards that exist; anything that
    # isn't a number just starts at the first card.
    try:
        start = int(request.args.get("s", "1"))
    except ValueError:
        start = 1
    start = min(max(start, 1), len(deck["cards"]))

    return render_template(
        "wrapped.html",
        window=window,
        deck=deck,
        start=start,
        still=request.args.get("quieto") == "1",
        # Numbers are formatted by wrapped.py's one function, so the page
        # and the Boleta image print them identically ("1.234,5").
        fmt=wrapped.fmt_num,
        simulated=today.isoformat() if simulated else None,
    )


@app.route("/api/points")
@login_required
def api_points():
    """
    JSON API used ONLY by the live points preview in new_asado.html.

    @login_required like every other route: this was missing until a
    v1.0 audit caught it, making it the one endpoint in the whole app
    reachable without an account. Nothing here reads or writes the
    database, so nothing private leaked — but it did let an anonymous
    caller probe the scoring weights by trying combinations, and an
    unauthenticated endpoint is a liability regardless. The page that
    uses it is itself behind a login, so requiring one costs nothing.
    The browser sends the current form selections as URL query
    parameters, and this route calls the EXACT SAME calcular_puntos()
    (ajustes.py, with the backoffice's current weights) that saves real data — so the preview can never drift out
    of sync, no matter how the formula changes later (new weights, new
    coefficients, or a completely restructured equation).

    tipo_carne is read with getlist(), not get() — an asado can have
    more than one Tipo de Carne selected at once (only the
    highest-weight one actually counts, see ajustes.Puntos.shared_weights()).
    """
    tipo_carne_list = request.args.getlist("tipo_carne")
    coccion = request.args.get("coccion", "")
    superficie = request.args.get("superficie", "")
    local = request.args.get("local", "")
    rol = request.args.get("rol", "")

    points = current_puntos().calcular_puntos(tipo_carne_list, coccion, superficie, local, rol)
    return jsonify({"points": points})


def cortes_alfabeticos():
    """
    CORTES_VACUNO's cut names, sorted for display.

    config.py keeps them in ANATOMICAL order (front to back), which is
    what makes that file readable against the drawing — the section
    comments there mirror a butcher's chart. But that order is useless
    for FINDING a cut you already have a name for, which is what the
    picker and the reference list are actually for. So the storage
    order and the display order are deliberately different, and this is
    the one place that decides the display one.

    Sorted on an accent-stripped key so "Entraña" lands under E where a
    Spanish speaker looks for it. Python's default string sort compares
    raw code points, which puts every accented letter after the whole
    unaccented alphabet — fine for the current list, wrong the moment a
    cut starting with "Ñ" or "Á" is added.
    """
    def sort_key(nombre):
        stripped = unicodedata.normalize("NFD", nombre.lower())
        return "".join(c for c in stripped if unicodedata.category(c) != "Mn")

    return sorted(CORTES_VACUNO, key=sort_key)


def backup_current_group():
    """
    Automatic backup of the CURRENT group's database - after a new asado
    is added, and after one is confirmed (the moment its points enter
    the standings, issue #17). See backup_db.py for why this is a safe
    SQLite-level backup and not just a file copy.

    Called AFTER the commit, and never raises: if the backup itself
    fails (disk full, permissions, etc.), the user's asado is still
    saved and the page still loads normally - a failed backup must never
    look like a failed save. The current group's file goes into that
    group's own folder (backups/<slug>/), so each group's 14-day
    retention only counts and prunes its own snapshots, and test runs
    that point GROUPS_DIR at throwaway files back those up, not the
    real ones.
    """
    try:
        slug = current_group()["slug"]
        backup_database(
            database=group_db_path(slug, GROUPS_DIR),
            backup_dir=os.path.join(BACKUP_ROOT, slug),
        )
    except Exception as e:
        print(f"Warning: automatic backup failed: {e}")


def submit_labels(status=None):
    """
    The asado form's save-button text, for a date that's already here
    ("past") and for one still ahead ("future"). The form's JavaScript
    switches between the two as the date is typed, so the button always
    says what saving will actually DO (issue #17):
      * creating (status None): "Añadir Asado" / "Planificar Asado";
      * editing a PLANNED asado: once its date has come, saving confirms
        it, so "Confirmar Asado"; before that it's an ordinary save;
      * editing a CONFIRMED asado: always "Guardar Cambios" (a future
        date makes it planned again - the form says so in a note).
    """
    if status is None:
        return {"past": "Añadir Asado", "future": "Planificar Asado"}
    if status == asado_record.PLANIFICADO:
        return {"past": "Confirmar Asado", "future": "Guardar Cambios"}
    return {"past": "Guardar Cambios", "future": "Guardar Cambios"}


def current_actor():
    """Who is making this change, in the shape asado_record wants for
    the activity log: the logged-in MEMBER id and display name (see
    load_logged_in_user())."""
    return asado_record.Actor(user_id=g.user_id, name=g.name)

@app.route("/asado/new", methods=["GET", "POST"])
@login_required
def new_asado():
    """
    ADD ASADO PAGE.
    GET  -> just show the empty form.
    POST -> the form was submitted; save the new asado + its participants.
    """
    db = get_db()

    if request.method == "POST":
        # --- Was this form already submitted? Check FIRST, before any
        # write, because this is the one failure mode where doing the
        # work twice produces a real, visible duplicate.
        #
        # A user reported adding one asado and getting two, one second
        # apart. The cause was a double-tap: nothing in the form
        # stopped a second submission, and /asado/new is the only POST
        # route in this app with no natural uniqueness backstop (a
        # duplicate user or location is rejected by a UNIQUE column or
        # a name check; an edit is idempotent; a delete no-ops). So it
        # got one here, explicitly.
        #
        # Two layers, same shape as every other validated field in this
        # app: the form also disables its submit button on the way out
        # (see _asado_form.html), which stops the double-tap before it
        # becomes a request at all — and this, which holds even with
        # JavaScript off or against a deliberately replayed POST.
        #
        # WHAT THIS DOES AND DOESN'T COVER, measured rather than
        # assumed. The token is minted per RENDER, so:
        #   * the same rendered form submitted twice — a double-tap, a
        #     back-button return to a CACHED page, a replayed POST —
        #     presents an already-spent token and is refused. This is
        #     the reported bug, and it is closed.
        #   * a form the browser genuinely RE-FETCHED carries a fresh,
        #     valid token and is accepted. From here that is
        #     indistinguishable from someone deliberately entering a
        #     second asado with the same details, so it is allowed.
        # There is deliberately NO content-based check ("same name and
        # date within N seconds"): the group really does hold two
        # asados on one day, and silently refusing a legitimate save
        # would be a worse failure than a rare duplicate that takes
        # two clicks to delete.
        #
        # It stays HERE, not in asado_record: it's about HTTP
        # double-submits, not about what makes an asado valid.
        if not consume_form_token():
            return redirect(url_for(
                "index",
                success="Este formulario ya fue enviado. Si no ves tu asado "
                        "en la lista, volvé a cargarlo.",
            ))

        # Everything else — validation, frozen weights, the child rows,
        # the activity log, "Guardar esta ubicación", the commit — is
        # asado_record.create(). If it raises AsadoInvalid, nothing was
        # written; the message is meant for the user.
        data = asado_record.read_form(request.form)
        try:
            # Photos picked on the form (issue #28) were already uploaded
            # to Cloudinary by the browser; the form only carries their
            # ids. read_uploads() CHECKS each one against Cloudinary's
            # signature before create() saves it with the asado.
            data.fotos = fotos.read_uploads(request.form, fotos.load_config(), current_group()["slug"])
            asado_record.create(db, data, current_actor(), current_puntos())
        except (asado_record.AsadoInvalid, fotos.FotosInvalid) as e:
            return redirect(url_for("new_asado", error=str(e)))

        # Automatic backup, every time a new asado is added (AFTER the
        # commit, never fatal - see backup_current_group()).
        backup_current_group()

        # A future-dated asado was saved as PLANNED (issue #17): say so,
        # otherwise "where are my points?" is the first thing someone
        # asks. A confirmed one needs no message - it's in the list.
        if asado_record.status_for(data.date) == asado_record.PLANIFICADO:
            return redirect(url_for(
                "index",
                success=f"Asado planificado para el {data.date}. Va a sumar puntos cuando "
                        "alguien lo confirme, el día del asado o después.",
            ))
        return redirect(url_for("index"))  # redirect back to the home page

    # GET request: just show the blank form — same shared partial
    # (_asado_form.html) that view_asado()'s edit form uses below,
    # here in "create mode": asado=None and no existing_participants
    # means it renders one blank participant row instead of prefilling.
    # The calendar's "+" on a day links here with ?date=YYYY-MM-DD (#5),
    # to start the form on that day. Only a REAL date gets through
    # (date.fromisoformat); anything else is ignored, so nothing typed
    # into the URL is ever echoed back into the page.
    prefill_date = ""
    try:
        prefill_date = date.fromisoformat(request.args.get("date", "")).isoformat()
    except ValueError:
        pass

    return render_template(
        "new_asado.html",
        prefill_date=prefill_date,
        asado=None,
        existing_participants=[],
        existing_tipos_carne=[],
        existing_cortes=[],
        form_action=url_for("new_asado"),
        submit_labels=submit_labels(),
        # Only ever populated when redirected here after a failed
        # validation (see the duplicate-participant check above) —
        # same lightweight ?error= pattern every other route uses.
        error=request.args.get("error"),
        **asado_form_context(db),
    )


@app.route("/asado/<int:asado_id>")
@login_required
def view_asado(asado_id):
    """
    DETAIL PAGE for one asado: a read-only summary by default, with a
    hidden (until "Editar" is clicked) copy of the shared create/edit
    form (_asado_form.html), prefilled with the asado's current values
    — ANY logged-in user can edit ANY asado here and save (see
    edit_asado() below); only an admin sees the delete button (see
    delete_asado() below and view_asado.html).
    """
    db = get_db()

    asado = db.execute(
        "SELECT * FROM asados WHERE id = ?", (asado_id,)
    ).fetchone()

    if asado is None:
        # No asado has this id (bad/old link, or it was deleted) —
        # without this check, asado would be None and the template's
        # {{ asado.nombre }} would crash the whole page with a 500
        # error instead of a normal "not found" response.
        return "Asado no encontrado.", 404

    # ONE query serves both halves of the page: the read-only view
    # needs name/rol/points to display, and the (hidden) edit form
    # needs user_id/rol to prefill its participant rows.
    participants = db.execute(
        """
        SELECT participations.user_id, users.name, participations.rol, participations.points
        FROM participations
        JOIN users ON participations.user_id = users.id
        WHERE participations.asado_id = ?
        ORDER BY participations.id
        """,
        (asado_id,),
    ).fetchall()
    existing_participants = [{"user_id": p["user_id"], "rol": p["rol"]} for p in participants]

    # Every Tipo de Carne selected for this asado (minimum one) — the
    # list of raw names prefills the edit form's repeatable rows, and
    # the "; "-joined string is what the read-only summary above it shows.
    tipo_carne_rows = db.execute(
        "SELECT tipo_carne FROM asado_tipo_carne WHERE asado_id = ? ORDER BY id",
        (asado_id,),
    ).fetchall()
    existing_tipos_carne = [row["tipo_carne"] for row in tipo_carne_rows]

    # The individual cuts, same shape and same two uses as the Tipo de
    # Carne list above (raw list prefills the edit form's chips, joined
    # string shows in the read-only summary). Often empty — cuts only
    # exist for beef asados, and only when someone bothered to pick
    # them, so every asado created before this feature has none.
    corte_rows = db.execute(
        "SELECT corte FROM asado_cortes WHERE asado_id = ? ORDER BY id",
        (asado_id,),
    ).fetchall()
    existing_cortes = [row["corte"] for row in corte_rows]

    return render_template(
        "view_asado.html",
        # The Galería (issue #28): oldest first, so the first one - the
        # Portada shown on the home page's card - comes first here too.
        fotos=fotos.fotos_for(db, asado_id),
        asado=asado,
        participants=participants,
        existing_participants=existing_participants,
        existing_tipos_carne=existing_tipos_carne,
        tipos_carne_display="; ".join(existing_tipos_carne),
        existing_cortes=existing_cortes,
        cortes_display="; ".join(existing_cortes),
        form_action=url_for("edit_asado", asado_id=asado_id),
        submit_labels=submit_labels(asado["status"]),
        success=request.args.get("success"),
        error=request.args.get("error"),
        # What this asado already has, so a RETIRED option it uses stays
        # in its dropdown (see asado_form_context()).
        **asado_form_context(db, ya_tenia={
            "carne": existing_tipos_carne, "coccion": [asado["coccion"]],
            "superficie": [asado["superficie"]], "local": [asado["local"]],
            "rol": [p["rol"] for p in participants],
        }),
    )


@app.route("/asado/<int:asado_id>/edit", methods=["POST"])
@login_required
def edit_asado(asado_id):
    """
    Saves changes to an existing asado. ANY logged-in user may edit ANY
    asado — unlike deleting (admin-only, see delete_asado below), Phase
    3 deliberately does NOT restrict editing to "your own" entries.

    The work itself is asado_record.update(): it re-freezes every weight
    from the CURRENT settings (an edit is a new "freezing
    moment"), replaces participants / tipos / cortes WHOLESALE, logs
    exactly which fields changed, and commits — or raises without
    writing anything, so a refused edit leaves the asado as it was.
    """
    db = get_db()
    try:
        old_status, new_status = asado_record.update(
            db, asado_id, asado_record.read_form(request.form), current_actor(), current_puntos())
    except asado_record.AsadoNotFound:
        return "Asado no encontrado.", 404
    except asado_record.AsadoInvalid as e:
        return redirect(url_for("view_asado", asado_id=asado_id, error=str(e)))

    # Saving a planned asado on or after its date CONFIRMS it (issue
    # #17): its points enter the standings right now, so it gets a
    # backup like a brand-new asado does, and a message saying so.
    if (old_status, new_status) == (asado_record.PLANIFICADO, asado_record.CONFIRMADO):
        backup_current_group()
        message = "Asado confirmado: ya suma puntos."
    elif (old_status, new_status) == (asado_record.CONFIRMADO, asado_record.PLANIFICADO):
        message = ("Asado actualizado. Como su fecha es futura, quedó planificado "
                   "y no suma puntos hasta que se confirme.")
    else:
        message = "Asado actualizado."
    return redirect(url_for("view_asado", asado_id=asado_id, success=message))


@app.route("/cortes")
@login_required
def cortes_page():
    """
    "Cortes de Vacuno" — a standalone reference page: every individual
    beef cut this app knows about, plus the small-icon legend for the
    non-beef Tipo de Carne categories.

    Reference only. Nothing here is saved, and nothing here scores —
    the cuts are descriptive (see config.py's NON-SCORING banner). The
    same list also appears as a picker inside the asado form; this page
    is for looking one up when you're not mid-form.

    @login_required like (almost) every other route. A v1.0 audit found
    /api/points sitting undecorated and made the rule explicit: the
    decorator is part of adding a route. There are exactly three
    legitimate exceptions in this app — /login, /logout, and the
    token-gated CSV export — and this is not a fourth.

    Touches no GROUP database: the cuts come from config.py, the meat
    icons from the backoffice's settings (accounts.db).
    """
    return render_template(
        "cortes.html",
        cortes_options=cortes_alfabeticos(),
        cortes_nombres={slug: nombre for nombre, slug in CORTES_VACUNO.items() if slug},
        iconos_tipo_carne=current_puntos().iconos_tipo_carne,
    )


@app.route("/herramientas")
@login_required
def herramientas_page():
    """
    "Herramientas": the navbar's entry point to the group's TOOLS -
    pages that help plan or look something up, but record nothing.
    Today that's the Calculadora de Asado. Touches no database: it's a
    list of links, so a new tool is one more card in herramientas.html.
    """
    return render_template("herramientas.html")


@app.route("/calculadora")
@login_required
def calculadora_page():
    """
    "Calculadora de Asado": how much meat (split by type), charcoal,
    bread, drinks, salad and salt to buy for a group. All the maths and
    every parameter live in calculadora.py; this route only reads the
    query string and renders.

    A plain GET form, like Resumen's filters: the result is a URL you
    can bookmark or send to the group, the back button works, and no
    JavaScript copy of the maths exists to drift from the Python one.

    Like /cortes it touches no database and saves nothing. Reached from
    a button on the home page rather than the navbar (a new nav link
    would mean re-measuring the navbar's breakpoint - see CLAUDE.md).
    """
    entrada = calculadora.leer_entrada(request.args)
    return render_template(
        "calculadora.html",
        entrada=entrada,
        resultado=calculadora.calcular(entrada),
        carnes=calculadora.CARNES,
        modalidades=calculadora.MODALIDADES,
        parrillas=calculadora.PARRILLAS,
        max_personas=calculadora.MAX_PERSONAS,
        gramos_por_porcion=calculadora.GRAMOS_POR_PORCION,   # for the "Cómo se calcula" line
        factor_persona=calculadora.FACTOR_PERSONA,
        fmt_kg=calculadora.fmt_kg,
        fmt_num=calculadora.fmt_num,
    )


@app.route("/asado/<int:asado_id>/delete", methods=["POST"])
@admin_required
def delete_asado(asado_id):
    """
    Admin-only: permanently deletes an asado and ALL its participations
    (i.e. every participant's points for that event too). No server-side
    "are you sure" step — view_asado.html's delete button has a JS
    confirm() instead, the same pattern delete_user_route already uses.
    """
    db = get_db()
    # asado_record.delete() logs the deletion, removes every child row
    # (asado_record.CHILD_TABLES — the ONE list of them) and then the
    # asado, and commits. Who may delete is decided here, by
    # @admin_required above.
    # Its photos' Cloudinary ids, read BEFORE the delete removes the rows
    # (issue #28): the files on Cloudinary are deleted after the commit.
    public_ids = [row["public_id"] for row in db.execute(
        "SELECT public_id FROM asado_fotos WHERE asado_id = ?", (asado_id,))]
    try:
        asado_record.delete(db, asado_id, current_actor())
    except asado_record.AsadoNotFound:
        return "Asado no encontrado.", 404
    # After the commit, and never able to fail the delete: if Cloudinary
    # can't be reached, the asado is gone anyway and the leftover photos
    # are what cleanup_fotos.py lists later (an agreed trade-off - a
    # third-party outage must not make an asado undeletable).
    delete_photo_files(public_ids)
    return redirect(url_for("index", success="Asado eliminado."))


# ---------------------------------------------------------------------
# PHOTOS (issue #28) - see fotos.py for how an upload works end to end
# ---------------------------------------------------------------------
def delete_photo_files(public_ids):
    """Deletes photo FILES on Cloudinary, best effort: every failure is
    left for cleanup_fotos.py, nothing here raises. Called only after the
    database change is committed, so the app never shows a photo row
    whose file it already deleted."""
    config = fotos.load_config()
    if config is None:
        return
    for public_id in public_ids:
        fotos.destroy(config, public_id)


@app.route("/fotos/firma", methods=["POST"])
@login_required
def fotos_firma():
    """
    A signature for ONE photo upload, as JSON, for the browser to send
    to Cloudinary with the photo (see fotos.upload_params()). POST, not
    GET, so it goes through the CSRF check like every other state-
    changing request: a signature lets someone use our Cloudinary
    account, so another site mustn't be able to ask for one on a
    member's behalf.

    The photo limit isn't checked here - a signature costs nothing, and
    the limit is enforced where photos are actually saved.
    """
    config = fotos.load_config()
    if config is None:
        return jsonify({"error": "Las fotos no están configuradas en este servidor."}), 503
    return jsonify(fotos.upload_params(config, current_group()["slug"]))


@app.route("/asado/<int:asado_id>/fotos", methods=["POST"])
@login_required
def add_fotos_route(asado_id):
    """
    Adds photos to an existing asado. Any member may (same as editing -
    see "Edit/delete permissions" in CLAUDE.md). The browser has already
    uploaded them to Cloudinary; the form carries only their ids, and
    each is checked against Cloudinary's signature before it's saved.
    """
    db = get_db()
    try:
        uploads = fotos.read_uploads(request.form, fotos.load_config(), current_group()["slug"])
        if not uploads:
            return redirect(url_for("view_asado", asado_id=asado_id, error="No llegó ninguna foto."))
        fotos.add_fotos(db, asado_id, uploads, current_actor())
    except LookupError:
        return "Asado no encontrado.", 404
    except fotos.FotosInvalid as e:
        return redirect(url_for("view_asado", asado_id=asado_id, error=str(e)) + "#galeria")
    added = len(uploads)
    message = "Foto añadida." if added == 1 else f"{added} fotos añadidas."
    return redirect(url_for("view_asado", asado_id=asado_id, success=message) + "#galeria")


@app.route("/asado/<int:asado_id>/fotos/<int:foto_id>/delete", methods=["POST"])
@login_required
def delete_foto_route(asado_id, foto_id):
    """
    Deletes one photo: only whoever added it, or an admin (agreed in the
    design for issue #28 - open adding, restricted deleting, the same
    asymmetry as asados themselves, plus "you can remove your own
    mistaken upload"). The template hides the button from everyone
    else; this is the check that actually counts.
    """
    db = get_db()
    try:
        public_id = fotos.delete_foto(db, asado_id, foto_id, current_actor(), is_admin=(g.role == "admin"))
    except LookupError:
        return "Foto no encontrada.", 404
    except PermissionError:
        return "Solo quien subió la foto, o un admin, puede eliminarla.", 403
    delete_photo_files([public_id])
    return redirect(url_for("view_asado", asado_id=asado_id, success="Foto eliminada.") + "#galeria")


@app.route("/base-asados")
@login_required
def base_asados():
    """
    "Base de Asados": a flat, spreadsheet-style table — one row per
    PARTICIPATION rather than per asado (see BASE_ASADOS_QUERY above).
    Meant for scanning/sorting like a spreadsheet, and for the CSV
    export below.

    PAGINATED (?page=2), BASE_ASADOS_PAGE_SIZE rows at a time — the CSV
    export below intentionally does NOT paginate (it's a "give me
    everything" download, not a page you're scrolling through), so the
    LIMIT/OFFSET here is added on top of BASE_ASADOS_QUERY only in this
    route, never touching BASE_ASADOS_QUERY itself.
    """
    db = get_db()
    page = parse_page_number(request.args.get("page"))

    total_count = db.execute("SELECT COUNT(*) FROM participations").fetchone()[0]
    total_pages = max(1, -(-total_count // BASE_ASADOS_PAGE_SIZE))  # ceiling division
    page = min(page, total_pages)
    offset = (page - 1) * BASE_ASADOS_PAGE_SIZE

    rows = db.execute(
        BASE_ASADOS_QUERY + " LIMIT ? OFFSET ?", (BASE_ASADOS_PAGE_SIZE, offset)
    ).fetchall()

    return render_template(
        "base_asados.html", rows=rows, page=page, total_pages=total_pages
    )


def sanitize_csv_cell(value):
    """
    Defends against "CSV/Excel formula injection": if a cell's text
    STARTS WITH =, +, -, or @, spreadsheet programs (Excel, Google
    Sheets, LibreOffice) may interpret it as a FORMULA instead of plain
    text when the file is opened, rather than showing it as literal
    text. Several fields exported here are free text a group member
    controls themselves — an asado's nombre/location, or their own
    display name via the Configuración page — so without this, someone
    could plant something like "=HYPERLINK(...)" in their own name and
    have it execute in whoever's spreadsheet program opens this export.

    Prefixing with a single quote/apostrophe forces spreadsheet programs
    to treat the cell as literal text; it's invisible in every other
    program that reads CSV files (including re-importing this same file).
    Only touches actual strings — numeric columns (points, weights,
    coordinates, ids) come back from sqlite3 as int/float, never str,
    so they pass through untouched.
    """
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def build_base_asados_csv_response():
    """
    Builds the actual CSV Response — the header row, every sanitized
    cell, the BOM prefix, the attachment headers. Shared by BOTH CSV
    routes below (the login-gated one a browser downloads from, and the
    token-gated one Google Sheets fetches) so there is exactly ONE
    place that decides what "the CSV export" contains — same reasoning
    as BASE_ASADOS_QUERY itself being the one place that decides what
    "Base de Asados" means, or config.py's FORMULA being the one place
    the points formula is written. Two copies of this column list would
    eventually drift (the same lesson as index()/edit_asado()'s
    "reorder the headers, forget the cells" bug from the 1.0.0 audit —
    a second identical copy is just a second chance to make that
    mistake).
    """
    db = get_db()
    # Confirmed asados only - see BASE_ASADOS_CSV_QUERY for why.
    rows = db.execute(BASE_ASADOS_CSV_QUERY).fetchall()

    # csv.writer wants a file-like object to write into; io.StringIO
    # gives us an in-memory "file" so we never touch the disk for this.
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Participation ID", "Asado ID", "Fecha", "Nombre Asado",
        "Tipo Carne", "Peso Tipo Carne", "Cocción", "Peso Cocción",
        "Superficie", "Peso Superficie", "Local", "Peso Local",
        "Ubicación", "Latitud", "Longitud", "Personas", "Peso Total (kg)",
        "Usuario", "Nombre", "Rol", "Peso Rol", "Puntos",
    ])
    for row in rows:
        writer.writerow([
            sanitize_csv_cell(value) for value in (
                row["participation_id"], row["asado_id"], row["date"], row["nombre"],
                row["tipo_carne"], row["tipo_carne_weight"], row["coccion"], row["coccion_weight"],
                row["superficie"], row["superficie_weight"], row["local"], row["local_weight"],
                row["location"], row["latitude"], row["longitude"], row["people"], row["total_weight"],
                row["username"], row["name"], row["rol"], row["rol_weight"], row["points"],
            )
        ])

    # "﻿" is a UTF-8 BOM (byte-order mark). Excel on Windows needs
    # it to correctly detect UTF-8 and render accented characters
    # (ñ, ó, í, etc.) instead of garbling them — invisible in every
    # other program that opens this file, including Google Sheets'
    # own IMPORTDATA() parser.
    csv_data = "﻿" + output.getvalue()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=base_asados.csv"},
    )


@app.route("/base-asados/csv")
@login_required
def base_asados_csv():
    """Exports ALL rows (ignoring pagination — this is a full download,
    not a scrolled-through page) as a downloadable CSV file."""
    return build_base_asados_csv_response()


# ---------------------------------------------------------------------
# /export/base-asados.csv — the same CSV, for Google Sheets/Looker Studio
# ---------------------------------------------------------------------
# WHY THIS ROUTE EXISTS, AND WHY IT'S SHAPED THE WAY IT IS:
#
# Looker Studio (formerly Google Data Studio) has no SQLite connector
# at all — it only talks to things like Google Sheets, BigQuery, or a
# handful of specific databases. The bridge is: this endpoint serves
# the exact same CSV as base_asados_csv() above, a Google Sheet cell
# runs =IMPORTDATA() against this URL (Sheets refreshes that on its
# own every couple of hours, and instantly on demand), and Looker
# Studio connects to that Sheet with its ordinary, built-in Sheets
# connector. Nothing new on the Looker Studio side, nothing new in
# Google Cloud — the only new piece is this one route.
#
# It CANNOT use @login_required like every other route (deliberately,
# not an oversight — see the audit note in CLAUDE.md about routes
# missing that decorator): Sheets' IMPORTDATA() has no way to fill in a
# username/password or carry a session cookie, it just fetches a URL.
# So this route is gated by EXPORT_TOKEN instead — a long random
# secret in the query string, checked with secrets.compare_digest()
# rather than "!=" specifically because this token is a single,
# long-lived secret guarding real personal data (names, addresses,
# points) over a path with NO login at all; that's a meaningfully
# higher bar than the CSRF token's plain "!=" comparison elsewhere in
# this file, which is per-session, short-lived, and only ever
# compared against requests that already carry a valid login cookie.
# compare_digest() takes the same amount of time regardless of how
# much of the token matches, which is what actually defeats a
# timing-based guessing attack — a plain "!=" leaks a few nanoseconds
# of extra time per correct leading character, in principle enough to
# brute-force the token character by character given enough requests.
#
# A missing or wrong token gets a bare 403 with no CSV body — never a
# 200 with partial or dummy data, and never a different error message
# for "missing" vs "wrong" (either would help an attacker narrow down
# what's going on).
#
# Since v2.0 each GROUP has its own token (asado_groups.export_token in
# accounts.db), and the token is what decides whose data comes back —
# there's no login here to say which group someone is in.
# find_group_by_export_token() compares against every group's token in
# constant time. use_group() (not a plain "g.group = ...") matters
# here: if the person fetching this happens to be logged in to a
# DIFFERENT group in the same browser, their own group's database is
# already open on this request, and use_group() closes it so the CSV
# can only ever come from the group the token belongs to.
@app.route("/export/base-asados.csv")
def base_asados_csv_export():
    submitted = request.args.get("token", "")
    group = find_group_by_export_token(get_accounts_db(), submitted)
    if group is None:
        return "Acceso denegado: token inválido o ausente.", 403
    use_group(group)
    return build_base_asados_csv_response()


@app.route("/actividad")
@login_required
def activity_log_page():
    """
    "Registro de Actividad": a chronological feed of who created,
    edited, or deleted which asado, and when — the activity_log table
    populated by log_create()/log_edit()/log_delete() (see
    activity_log.py) from new_asado(), edit_asado(), and delete_asado()
    above.

    Visible to EVERY logged-in user, not just admins — deliberately the
    same visibility as editing itself (see CLAUDE.md's "Edit/delete
    permissions" note: any user can edit any asado). Since that
    openness already exists, this log is what makes it accountable/
    transparent to the whole group, not something that itself needs
    restricting.

    Newest first, paginated like index()/base_asados() above.
    """
    db = get_db()
    page = parse_page_number(request.args.get("page"))

    total_count = db.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0]
    total_pages = max(1, -(-total_count // ACTIVITY_LOG_PAGE_SIZE))  # ceiling division
    page = min(page, total_pages)
    offset = (page - 1) * ACTIVITY_LOG_PAGE_SIZE

    entries = db.execute(
        "SELECT * FROM activity_log ORDER BY id DESC LIMIT ? OFFSET ?",
        (ACTIVITY_LOG_PAGE_SIZE, offset),
    ).fetchall()

    # One small extra query per entry for its field-level changes (only
    # 'edit' entries ever have any) — same "fine at this app's scale"
    # tradeoff index() already makes fetching each asado's participants.
    entries_with_changes = []
    for entry in entries:
        changes = db.execute(
            "SELECT field_label, old_value, new_value FROM activity_log_changes WHERE log_id = ? ORDER BY id",
            (entry["id"],),
        ).fetchall()
        entries_with_changes.append({"entry": entry, "changes": changes})

    return render_template(
        "activity_log.html",
        entries=entries_with_changes,
        page=page,
        total_pages=total_pages,
    )


# Full Spanish weekday names in SQLite's strftime('%w') order, where
# 0 is SUNDAY (not Monday, unlike DIAS_SEMANA above, which is in the
# calendar's display order). Indexed by that number, so it must stay
# in this order: build_resumen_kpis() looks the day up by position.
DIAS_SEMANA_SQLITE = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]

def _leaders(rows):
    """
    Given rows of (label, count) sorted by count DESCENDING, return every
    label tied for first place plus that count: (["Leña y/o Carbón"], 124),
    or (["Sábado", "Domingo"], 40) on a tie. ([], 0) when there are none.

    Ties are SHOWN, never broken. Picking one winner by name would quietly
    decide it on a technicality, and the project's rule is that the
    competition has to be fair and transparent.
    """
    if not rows:
        return [], 0
    top = rows[0][1]
    return [row[0] for row in rows if row[1] == top], top


def longest_streak(iso_dates):
    """
    The longest run of CONSECUTIVE calendar days in iso_dates (any order,
    duplicates fine - two asados on one day are still one day). Returns
    (length, first_day, last_day) as (int, date, date), picking the MOST
    RECENT run when several share the longest length, plus how many runs
    share it: (length, first, last, ties). (0, None, None, 0) for no dates.

    Plain Python rather than SQL: the "gaps and islands" query that does
    this in SQLite works, but is much harder to read than this loop for
    anyone learning, and the list is a few hundred dates at most.
    """
    days = sorted({date.fromisoformat(d) for d in iso_dates})
    if not days:
        return 0, None, None, 0
    best_len, best_first, best_last, ties = 0, None, None, 0
    run_first = prev = days[0]
    # The sentinel None at the end closes the last run inside the loop,
    # so there's no separate "and don't forget the final run" step.
    for day in days[1:] + [None]:
        if day is not None and (day - prev).days == 1:
            prev = day
            continue
        run_len = (prev - run_first).days + 1
        # A LATER run of the same length replaces the earlier one (the
        # elif below): the tile shows the most recent time it was reached.
        if run_len > best_len:
            best_len, best_first, best_last, ties = run_len, run_first, prev, 1
        elif run_len == best_len:
            best_first, best_last, ties = run_first, prev, ties + 1
        if day is not None:
            run_first = prev = day
    return best_len, best_first, best_last, ties


def build_resumen_kpis(db, user_id=None):
    """
    The headline tiles at the top of Resumen (issue #1): Asados, Puntaje
    Total, Puntaje Promedio, Cocción Preferida, Día Preferido, Días desde
    el último asado, Mayor racha.

    THEIR ONE FILTER IS A PERSON (the user's call): user_id=None means the
    whole group, a member id means "that person's numbers". They do NOT
    follow the standings table's Año/Semestre filters - always the whole
    history - and the page says so. Only confirmed asados count, as in
    every total in this app (ONLY_CONFIRMED, issue #17).

    Two different WHERE clauses, because the tiles have two grains:
    - asado_where: which ASADOS count. For a person, the asados they took
      part in. Used for Asados, Cocción, Día, the last asado and the
      streak - a big asado doesn't weigh more than a small one.
    - points_where: which PARTICIPATIONS count. For a person, only their
      own rows. Using asado_where here instead would add up EVERYONE's
      points at that person's asados, which is a different (and wrong)
      number. Puntaje Total and Promedio use this one.

    Returns a dict; "leader" entries are (labels, count) from _leaders(),
    so the template prints ties as "A / B".
    """
    asado_conditions, asado_params = [ONLY_CONFIRMED], []
    points_conditions, points_params = [ONLY_CONFIRMED], []
    if user_id is not None:
        asado_conditions.append(
            "asados.id IN (SELECT asado_id FROM participations WHERE user_id = ?)")
        asado_params.append(user_id)
        points_conditions.append("participations.user_id = ?")
        points_params.append(user_id)
    asado_where = " WHERE " + " AND ".join(asado_conditions)
    points_where = " WHERE " + " AND ".join(points_conditions)

    total_asados = db.execute(
        f"SELECT COUNT(*) FROM asados {asado_where}", asado_params
    ).fetchone()[0]

    total_points, avg_points = db.execute(
        f"""
        SELECT SUM(participations.points), AVG(participations.points)
        FROM participations
        JOIN asados ON participations.asado_id = asados.id
        {points_where}
        """,
        points_params,
    ).fetchone()

    coccion = _leaders(db.execute(
        f"""
        SELECT coccion, COUNT(*) AS n FROM asados {asado_where}
        GROUP BY coccion ORDER BY n DESC, coccion ASC
        """,
        asado_params,
    ).fetchall())

    # strftime('%w') gives the weekday as "0".."6" with 0 = Sunday; the
    # number becomes a Spanish name here in Python, since SQLite has no
    # idea of day names in any language. Ties are ordered Monday to
    # Sunday, like the calendar: (dow + 6) % 7 turns SQLite's
    # Sunday-first 0..6 into Monday-first 0..6.
    dia_rows = db.execute(
        f"""
        SELECT CAST(strftime('%w', asados.date) AS INTEGER) AS dow, COUNT(*) AS n
        FROM asados {asado_where}
        GROUP BY dow ORDER BY n DESC, (dow + 6) % 7 ASC
        """,
        asado_params,
    ).fetchall()
    dia = _leaders([(DIAS_SEMANA_SQLITE[row[0]], row[1]) for row in dia_rows])

    # Every distinct date, oldest first: the streak needs them all, and the
    # last one is also the "último asado". Confirmed asados are never in
    # the future (a future one is planned by definition), so the newest
    # date is always today or earlier.
    dates = [row[0] for row in db.execute(
        f"SELECT DISTINCT asados.date FROM asados {asado_where} ORDER BY asados.date",
        asado_params,
    ).fetchall()]
    last_date = date.fromisoformat(dates[-1]) if dates else None
    # Chile's "today" (asado_record.today()), never date.today(): the
    # server runs on UTC, which would add a day every evening.
    days_since_last = (asado_record.today() - last_date).days if last_date else None

    streak_len, streak_first, streak_last, streak_ties = longest_streak(dates)

    return {
        "total_asados": total_asados,
        "total_points": total_points,    # None when there are no participations
        "avg_points": avg_points,        # None when there are no participations
        "coccion": coccion,
        "dia": dia,
        "last_date": last_date,
        "days_since_last": days_since_last,
        "streak": {"days": streak_len, "first": streak_first, "last": streak_last, "ties": streak_ties},
    }


# Short Spanish month names for the race's timeline label ("mar 2026").
# Indexed 1..12, hence the empty first slot.
MESES_CORTOS = ["", "ene", "feb", "mar", "abr", "may", "jun",
                "jul", "ago", "sep", "oct", "nov", "dic"]


def competition_ranks(points):
    """
    "Standard competition" ranking, the one sport tables use: 1, 2, 2, 4.
    `points` must already be sorted from highest to lowest. Two people
    with the same points share a place, and the place after a tie is
    skipped (two people at #2 means nobody is #3).

    Ties are SHARED, never broken by name or by anything else: breaking
    them would quietly decide the competition on a technicality. (The
    list still has to be printed in SOME order, so tied people are
    listed by name - but they show the same number.)

    Points are compared ROUNDED to 2 decimals, the precision the app
    stores and shows: a sum of floats can come out as 33.00000000000001
    for one person and 33.0 for another, which would split a tie that
    everyone can see is a tie.
    """
    rounded = [round(p, 2) for p in points]
    return [1 + sum(1 for other in rounded if other > mine) for mine in rounded]


def build_ranking(db, where_sql, params):
    """
    The ranking at the top of Resumen (the "Ranking" redesign, issues #25
    and #14): the leader, one row per person with their place, a bar, the
    gap to whoever is ahead and how they moved since the last asado, and
    the data for the "Ver la temporada" replay.

    It follows the SAME filters as the standings table (Año/Semestre),
    passed in already built by resumen_page() as `where_sql` + `params`,
    so the ranking and the table can never disagree about the period.
    `where_sql` always includes ONLY_CONFIRMED (a planned asado earns
    nothing, issue #17) and is built only from hard-coded fragments; every
    submitted value travels in `params`.

    ONE query, every matching participation oldest first, and the rest in
    plain Python: the totals, the "before the last asado" standings and
    the month-by-month replay all need the same rows, and a few hundred
    rows are nothing to loop over. Easier to follow than three clever
    SQL queries that would each have to repeat the filters.

    Returns None when nobody has points in the period, otherwise a dict:
        entries      people in ranking order (points desc, then name)
        leaders      the entries in 1st place (more than one on a tie)
        lead_margin  how far 1st is ahead of the next place, or None
        runner_up    the entries right behind the leaders
        last_asado   {"nombre", "date"} of the latest asado counted
        race         {"labels": [...], "frames": [[points per entry]...]}
    """
    rows = db.execute(
        f"""
        SELECT asados.id AS asado_id, asados.nombre AS nombre, asados.date AS date,
               users.id AS user_id, users.name AS name,
               participations.rol AS rol, participations.points AS points
        FROM participations
        JOIN users ON participations.user_id = users.id
        JOIN asados ON participations.asado_id = asados.id
        {where_sql}
        ORDER BY asados.date, asados.id
        """,
        params,
    ).fetchall()
    if not rows:
        return None

    # --- Totals per person -------------------------------------------
    people = {}
    for row in rows:
        person = people.setdefault(row["user_id"], {
            "user_id": row["user_id"], "name": row["name"],
            "points": 0.0, "asados": 0, "asador": 0,
        })
        person["points"] += row["points"]
        person["asados"] += 1
        # "Asador" is the role that grills (config.py's ROL_WEIGHTS);
        # counting it gives the leader section its "N de asador" line.
        if row["rol"] == "Asador":
            person["asador"] += 1

    # Same order as the table's default sort: points, highest first, then
    # name. round() so float noise can't reorder two people on equal points.
    entries = sorted(people.values(), key=lambda p: (-round(p["points"], 2), p["name"]))
    for person in entries:
        person["points"] = round(person["points"], 2)
    for person, rank in zip(entries, competition_ranks([p["points"] for p in entries])):
        person["rank"] = rank

    # --- The gap to whoever is ahead ---------------------------------
    # "a 3.4 pts de Beto": the nearest person with MORE points. Someone
    # level with the person above them is "empate" instead - a gap of 0
    # would read as a typo.
    for i, person in enumerate(entries):
        person["gap"], person["ahead"], person["tied"] = None, None, False
        if person["rank"] == 1:
            continue
        ahead = next(p for p in reversed(entries[:i]) if p["points"] > person["points"])
        person["gap"] = round(ahead["points"] - person["points"], 2)
        person["ahead"] = ahead["name"]
        person["tied"] = any(p["points"] == person["points"] for p in entries if p is not person)

    # --- Movement since the last asado -------------------------------
    # The standings as they were BEFORE the latest asado counted here,
    # compared with now. One asado (the latest by date, then by id - two
    # asados on one day are still two asados), not one day. Someone whose
    # first asado of the period is that one has no "before": "nuevo".
    last_id = rows[-1]["asado_id"]
    before = {}
    for row in rows:
        if row["asado_id"] != last_id:
            before[row["user_id"]] = before.get(row["user_id"], 0.0) + row["points"]
    before_order = sorted(before.items(), key=lambda item: (-round(item[1], 2), people[item[0]]["name"]))
    before_rank = dict(zip([uid for uid, _ in before_order],
                           competition_ranks([pts for _, pts in before_order])))
    # With a single asado in the period there IS no before: everyone
    # would say "nuevo", which tells nobody anything. Show nothing then.
    show_movement = bool(before)
    for person in entries:
        if not show_movement:
            person["move"] = None
        elif person["user_id"] not in before_rank:
            person["move"] = "nuevo"
        else:
            person["move"] = before_rank[person["user_id"]] - person["rank"]

    # --- The replay: cumulative points at the end of each month ------
    # One frame per calendar month from the first asado's month to the
    # last one's, every person's running total at the END of that month.
    # Months with no asado still get a frame (nothing moves, which is
    # what happened), so the timeline reads as real time. The last frame
    # is the final standings, equal to entries' points.
    index_of = {p["user_id"]: i for i, p in enumerate(entries)}
    first = date.fromisoformat(rows[0]["date"])
    last = date.fromisoformat(rows[-1]["date"])
    labels, frames = [], []
    running = [0.0] * len(entries)
    pending = iter(rows)
    row = next(pending, None)
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        # Add every participation dated in this month. ISO dates compare
        # correctly as strings, so "YYYY-MM" is a plain prefix check.
        prefix = f"{year:04d}-{month:02d}"
        while row is not None and row["date"][:7] == prefix:
            running[index_of[row["user_id"]]] += row["points"]
            row = next(pending, None)
        labels.append(f"{MESES_CORTOS[month]} {year}")
        frames.append([round(value, 2) for value in running])
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    leaders = [p for p in entries if p["rank"] == 1]
    runner_up = [p for p in entries if p["rank"] == len(leaders) + 1]
    lead_margin = round(leaders[0]["points"] - runner_up[0]["points"], 2) if runner_up else None

    return {
        "entries": entries,
        "leaders": leaders,
        "runner_up": runner_up,
        "lead_margin": lead_margin,
        "top_points": entries[0]["points"],
        "last_asado": {"nombre": rows[-1]["nombre"], "date": date.fromisoformat(rows[-1]["date"])},
        "race": {"labels": labels, "frames": frames},
    }


@app.route("/resumen")
@login_required
def resumen_page():
    """
    "Resumen": a standings/position table — ONE ROW PER USER, with their
    totals across every participation that matches the current filters.

    Note the GRAIN, since this app now has three different table shapes
    and mixing them up is an easy mistake: index() is one row per ASADO,
    base_asados() is one row per PARTICIPATION, and this is one row per
    USER (a GROUP BY over participations). Don't try to reuse
    BASE_ASADOS_QUERY here.

    WHAT THE WEIGHT COLUMNS ARE, AND WHAT THEY ARE NOT
    --------------------------------------------------
    The five "Suma ..." columns are sums of the FROZEN WEIGHTS stored on
    each row (asados.tipo_carne_weight/coccion_weight/superficie_weight/
    local_weight and participations.rol_weight — see schema.sql), not a
    breakdown of where a user's points came from. They CAN'T be that:
    config.py's FORMULA is
    "(0.6 * carne + 0.4 * coccion) * superficie * local * rol", which is
    multiplicative, so an individual variable contributes no fixed,
    separable share of the total — superficie doesn't ADD anything, it
    SCALES whatever the carne/coccion part produced. So these columns
    answer "what kind of asados has this person been at?" (high Suma
    Superficie = mostly parrilla rather than horno de barro), which is a
    genuinely useful descriptive stat. They deliberately do NOT sum to
    "Puntos Totales", and no arrangement of them would — only
    SUM(participations.points) is the real scored total.

    Users with zero participations in the filtered period are omitted
    entirely rather than listed as a row of zeros — the JOIN below does
    this naturally, and a standings table listing people who weren't
    there is noise, not information.

    Filters (?year=&semester=) and sorting (?sort=&dir=) are all plain
    GET query params, same bookmarkable-URL approach as index()'s
    filters — so a sorted, filtered view can be linked/shared as-is, and
    the <select>s can auto-submit without any JavaScript fetch().
    """
    db = get_db()

    year_filter = request.args.get("year", "").strip()
    semester_filter = request.args.get("semester", "").strip()

    # Look the sort key up in the whitelist rather than trusting it —
    # see RESUMEN_SORT_COLUMNS' own comment for why this specific lookup
    # is what keeps the ORDER BY concatenation below safe.
    sort_key = request.args.get("sort", "").strip()
    if sort_key not in RESUMEN_SORT_COLUMNS:
        sort_key = RESUMEN_DEFAULT_SORT
    # Same idea for the direction: only two literal strings can ever
    # reach the SQL, chosen by an if/else, never interpolated from input.
    # Anything that isn't an explicit "asc" falls back to
    # RESUMEN_DEFAULT_DIRECTION, so the default lives next to
    # RESUMEN_DEFAULT_SORT at the top of this file rather than being
    # hard-coded here (they're one decision: "how does this table sort
    # before anyone touches it?").
    requested_dir = request.args.get("dir", "").strip().lower()
    direction = requested_dir if requested_dir in ("asc", "desc") else RESUMEN_DEFAULT_DIRECTION
    direction_sql = "ASC" if direction == "asc" else "DESC"

    conditions = []
    params = []

    if year_filter:
        conditions.append("strftime('%Y', asados.date) = ?")
        params.append(year_filter)

    # 1st semester = months 01-06, 2nd = 07-12. "Ambos" is simply the
    # absence of this filter (an empty value), exactly like every other
    # filter in this app — no third "both" branch is needed, since not
    # filtering IS "both".
    if semester_filter == "1":
        conditions.append("strftime('%m', asados.date) <= '06'")
    elif semester_filter == "2":
        conditions.append("strftime('%m', asados.date) >= '07'")

    # Always on: a planned asado earns nothing until it's confirmed
    # (issue #17), so it has no place in the standings.
    conditions.append(ONLY_CONFIRMED)

    where_clause = " WHERE " + " AND ".join(conditions)

    # A plain JOIN (not the LEFT JOIN that BASE_ASADOS_QUERY uses): this
    # query filters and aggregates ON asados columns, so a participation
    # whose asado row was somehow missing has nothing to contribute to a
    # standings row anyway.
    rows = db.execute(
        f"""
        SELECT
            users.id                            AS user_id,
            users.name                          AS name,
            COUNT(participations.id)            AS participations_count,
            SUM(asados.tipo_carne_weight)       AS sum_tipo_carne,
            SUM(asados.coccion_weight)          AS sum_coccion,
            SUM(asados.superficie_weight)       AS sum_superficie,
            SUM(asados.local_weight)            AS sum_local,
            SUM(participations.rol_weight)      AS sum_rol,
            AVG(participations.points)          AS avg_points,
            SUM(participations.points)          AS total_points
        FROM participations
        JOIN users ON participations.user_id = users.id
        JOIN asados ON participations.asado_id = asados.id
        {where_clause}
        GROUP BY users.id, users.name
        ORDER BY {RESUMEN_SORT_COLUMNS[sort_key]} {direction_sql}, users.name ASC
        """,
        params,
    ).fetchall()

    # The tiles' own filter (#1): ?persona=<member id>. Looked up in this
    # group's users table rather than trusted - anything that isn't a
    # whole number naming a real member means "the whole group", silently,
    # the same way a bad ?sort= falls back to the default. Only members
    # with at least one confirmed participation are offered: picking
    # someone who has never been to an asado would show a row of dashes.
    kpi_people = db.execute(
        f"""
        SELECT DISTINCT users.id, users.name
        FROM users
        JOIN participations ON participations.user_id = users.id
        JOIN asados ON participations.asado_id = asados.id
        WHERE {ONLY_CONFIRMED}
        ORDER BY users.name
        """
    ).fetchall()
    persona_arg = request.args.get("persona", "").strip()
    kpi_person = next((p for p in kpi_people if persona_arg.isdigit() and p["id"] == int(persona_arg)), None)

    # Same "only years that actually have an asado" approach as index(),
    # rather than hardcoding a range of years - CONFIRMED asados only, so
    # a planned asado next year doesn't add a year with nothing in it.
    available_years = [
        row["year"] for row in db.execute(
            f"SELECT DISTINCT strftime('%Y', date) AS year FROM asados WHERE {ONLY_CONFIRMED} ORDER BY year DESC"
        ).fetchall()
    ]

    return render_template(
        "resumen.html",
        rows=rows,
        available_years=available_years,
        semestres=SEMESTRES,
        selected_year=year_filter,
        selected_semester=semester_filter,
        sort_key=sort_key,
        direction=direction,
        # The headline tiles (#1) have their OWN filter, a person, and
        # ignore Año/Semestre - see build_resumen_kpis().
        kpis=build_resumen_kpis(db, kpi_person["id"] if kpi_person else None),
        kpi_person=kpi_person,
        kpi_people=kpi_people,
        # The ranking and its replay follow the SAME Año/Semestre filters
        # as the table (same where_clause/params), so the two can never
        # disagree about the period. It replaced the Plotly "Puntos
        # Acumulados" line chart: the replay tells the same story (who
        # passed whom, and when) as bars that reorder - see build_ranking().
        ranking=build_ranking(db, where_clause, params),
    )


# Spanish month abbreviations, index 0 = January — used only to build
# friendly x-axis labels for build_user_monthly_chart_data() below (the
# app's UI text is Spanish throughout, see CLAUDE.md's "Language
# conventions"; a plain SQLite strftime('%m', ...) only ever gives a
# zero-padded number, never a name).
MESES_ABREVIADOS = [
    "Ene", "Feb", "Mar", "Abr", "May", "Jun",
    "Jul", "Ago", "Sep", "Oct", "Nov", "Dic",
]


def build_user_monthly_chart_data(db, user_id):
    """
    Powers the profile page's bar chart: how many asados this user
    attended, per calendar month. Replaces the earlier cumulative-
    points step-line chart (v1.5.0) — the user's own request was a
    "simple bar chart with sum of asados by month", which is a COUNT
    of asados attended, not a sum of points scored: the points total
    already has its own stat-tile above this chart, and the group-wide
    points-over-time story already belongs to Resumen's ranking replay
    (see build_ranking()). One flat bar color — this user's own
    get_user_color() — not a magnitude-based color ramp: the dataviz
    skill's "one series -> one color" rule, since re-encoding the same
    count as both bar height AND a color gradient would be a redundant,
    misleading second encoding of one variable.

    Every month in the range gets a bar, INCLUDING months with zero
    asados — a `GROUP BY` only ever produces rows for months that
    actually have at least one asado, so this fills the gaps in Python
    afterwards. A quiet stretch (nothing attended for a few months) is
    real, meaningful information here, the same way build_resumen_chart_
    data() anchors every user's line to a shared start/end for an
    honest read — silently skipping straight from e.g. Mar to Jul would
    read as if no month existed in between, not as "zero, zero, zero".

    The range runs from this user's own EARLIEST participation month
    through the CURRENT real-world month (today), not their latest
    participation — so someone who hasn't been to anything in a while
    visibly shows that gap running right up to the present, instead of
    the chart quietly stopping the month they were last there (which
    would look identical to "still active, chart just not updated").
    """
    rows = db.execute(
        f"""
        SELECT strftime('%Y-%m', asados.date) AS month, COUNT(*) AS asado_count
        FROM participations
        JOIN asados ON asados.id = participations.asado_id
        WHERE participations.user_id = ? AND {ONLY_CONFIRMED}
        GROUP BY month
        ORDER BY month
        """,
        (user_id,),
    ).fetchall()

    if not rows:
        return {"months": [], "counts": [], "color": get_user_color(user_id)}

    counts_by_month = {row["month"]: row["asado_count"] for row in rows}

    # Walk every month from this user's earliest participation through
    # the current real-world month, filling in 0 for any month with no
    # asado of theirs — see the docstring above for why that matters.
    first_year, first_month = (int(part) for part in rows[0]["month"].split("-"))
    today = date.today()

    months = []
    counts = []
    year, month = first_year, first_month
    while (year, month) <= (today.year, today.month):
        key = f"{year:04d}-{month:02d}"
        months.append(f"{MESES_ABREVIADOS[month - 1]} {year}")
        counts.append(counts_by_month.get(key, 0))
        month += 1
        if month > 12:
            month = 1
            year += 1

    return {"months": months, "counts": counts, "color": get_user_color(user_id)}


@app.route("/usuario/<int:user_id>")
@login_required
def user_profile(user_id):
    """
    The OLD profile address. Since issue #34 a person's page is
    /perfil/<id> (member_profile() below); this only redirects there,
    so bookmarks and any link still pointing here keep working.

    The function keeps its name (user_profile) on purpose, so a stray
    url_for('user_profile', ...) doesn't break. The app's templates
    already link straight to member_profile via profile_url().
    """
    return redirect(url_for("member_profile", member_id=user_id))


def profile_history(db, member_id):
    """Every participation of one person, planned ones included (with
    their label), for the profile's folded "Todos sus asados" section.
    It's the table the old /usuario/<id> page had, kept so nothing is
    lost in the move to the new profile."""
    return db.execute(
        """
        SELECT asados.id AS asado_id, asados.date AS date, asados.nombre AS nombre,
               asados.status AS status,
               participations.rol AS rol, participations.points AS points
        FROM participations
        JOIN asados ON asados.id = participations.asado_id
        WHERE participations.user_id = ?
        ORDER BY asados.date DESC
        """,
        (member_id,),
    ).fetchall()


def render_profile(member_id, group_view=False):
    """
    Builds the profile page of `member_id` (issue #34).

    `is_own` = it's YOUR profile AND you didn't ask to see it "as the
    group". It's the only thing deciding what's shown to you alone (the
    "Editar perfil" / "Ver como el grupo" buttons and the "Lo que viene"
    strip). ?vista=grupo sets is_own False on purpose: what you see
    there is EXACTLY what someone else sees, because it comes from the
    same code path, not from a separate copy that could drift.

    All the computing lives in profiles.py (no Flask); this only joins
    it to the HTTP response.
    """
    db = get_db()
    data = profiles.build(db, get_accounts_db(), current_group(), member_id, asado_record.today())
    if data is None:
        # An id that isn't in THIS group: it may belong to another group
        # or not exist at all. Both get the same 404, without saying
        # which, so it never reveals who is in other groups.
        return "Perfil no encontrado.", 404
    mine = member_id == g.user_id
    return render_template(
        "profile.html",
        p=data,
        is_own=mine and not group_view,
        group_view=mine and group_view,
        profile_color=get_user_color(member_id),
        history=profile_history(db, member_id),
        chart_data=build_user_monthly_chart_data(db, member_id),
    )


@app.route("/perfil")
@login_required
def own_profile():
    """Your own profile. With ?vista=grupo, your profile as the others
    see it ("Ver como el grupo"). Any other ?vista value is ignored:
    that's the only view there is. The URL stays Spanish (/perfil): it's
    what members read in the address bar."""
    return render_profile(g.user_id, group_view=request.args.get("vista") == "grupo")


@app.route("/perfil/<int:member_id>")
@login_required
def member_profile(member_id):
    """
    Another member's profile, in the SAME group, by member id.

    By id, not by username: the login is only shown in /config
    (CLAUDE.md, "Display name vs. login username"), and putting it in
    the URL would show it in every link. If the id is yours, it sends
    you to /perfil, so your profile has a single address.
    """
    if member_id == g.user_id:
        return redirect(url_for("own_profile"))
    return render_profile(member_id)


# ---------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------
if __name__ == "__main__":
    # debug=True auto-reloads the server when you edit code, and shows
    # detailed error pages — great for development, turn OFF in production.
    app.run(debug=True, host="0.0.0.0", port=5000)
