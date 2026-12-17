# =====================================================================
# smoke_test.py  (part of the `smoke-test` Claude skill)
# One reusable "is it really done?" check for the whole app, replacing
# the ad-hoc test_client() scripts that used to be rewritten from
# scratch after every change.
#
#   python .claude/skills/smoke-test/smoke_test.py              # functional checks
#   python .claude/skills/smoke-test/smoke_test.py --real-copy  # + every page against a COPY of your real data
#   python .claude/skills/smoke-test/smoke_test.py --browser    # + Playwright layout sweep
#   python .claude/skills/smoke-test/smoke_test.py --all        # everything
#   (--keep leaves the throwaway folder behind so you can poke at it)
#
# Exit code 0 = every check passed, 1 = at least one FAIL.
#
# ---------------------------------------------------------------------
# THE ONE RULE THIS FILE IS BUILT AROUND: IT NEVER TOUCHES REAL DATA
# ---------------------------------------------------------------------
# CLAUDE.md says "a new script -> never import app". This file HAS to
# import app (that's the only way to drive it with test_client()), so
# it's the one deliberate exception, and it earns it like this:
#   1. Before importing anything from the project, it chdir()s into a
#      brand-new empty temp folder. app.py finds accounts.db, groups/,
#      backups/ and secret_key.txt by RELATIVE path (see CLAUDE.md,
#      "How the live deployment is actually wired up"), so from in
#      there every one of them resolves to a throwaway file.
#   2. It ALSO overwrites app.py's module-level path settings with
#      absolute temp paths (app.py keeps them module-level precisely so
#      a test can do this) - belt and braces, in case a path ever stops
#      being relative.
#   3. --real-copy never opens your real files for writing: it copies
#      them with SQLite's own backup API (same reason as brasa/backup_db.py -
#      a consistent snapshot, not a raw file copy) into the temp folder
#      and only ever runs GET requests against the copy.
#   4. At the very end it fingerprints (size + SHA-256) every real
#      database file it can see and FAILS LOUDLY if any changed during
#      the run. That's the proof, rather than trusting points 1-3.
# =====================================================================

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import traceback
import secrets
import urllib.error
from pathlib import Path
from urllib.parse import unquote, urlparse

# .claude/skills/smoke-test/smoke_test.py -> up three folders is the repo.
REPO_ROOT = Path(__file__).resolve().parents[3]

# Windows consoles default to a legacy code page and would crash on the
# Spanish text (ñ, á) that app.py prints or that error messages contain.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Routes that are allowed to answer WITHOUT a login. Exactly the three
# legitimate exceptions CLAUDE.md lists (plus Flask's own /static).
# Anything else that answers an anonymous request is a bug - the v1.0.0
# audit found /api/points sitting unprotected exactly like that.
PUBLIC_ENDPOINTS = {"static", "login", "logout", "base_asados_csv_export"}

# Viewport widths for the --browser sweep. The navbar breakpoint and the
# pixel just above it are ADDED at run time (navbar_breakpoint() reads
# the number out of style.css), so this list can't go stale when the
# breakpoint moves - a hard-coded 1168/1169 here did exactly that.
SWEEP_WIDTHS = [320, 375, 480, 768, 1024, 1280, 1440, 1600]

# The browser sweep runs with this as the logged-in display name: longer
# than .nav-username's 14ch cap, i.e. the WORST case for the navbar's
# width. The 1168px breakpoint was once measured with a 4-letter name
# and failed for everyone with a longer one.
LONG_DISPLAY_NAME = "Administrador Con Un Nombre Larguisimo"

# Same idea for the GROUP's name, which sits in the header since Brasa
# (3.0.0): longer than .nav-group-name's 18ch cap.
LONG_GROUP_NAME = "Parrilla de los Amigos de Siempre del Barrio"


def navbar_breakpoint():
    """The max-width of the @media block that turns on .nav-toggle (the
    hamburger) - i.e. the navbar's breakpoint, read from style.css."""
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    blocks = re.split(r"(?=@media\s*\()", css)
    for block in blocks:
        m = re.match(r"@media\s*\(max-width:\s*(\d+)px\)", block)
        if m and re.search(r"\.nav-toggle\s*\{\s*display:\s*block", block):
            return int(m.group(1))
    raise RuntimeError("couldn't find the navbar's @media block in style.css")


# ---------------------------------------------------------------------
# REPORTING - every check goes through check(), so the summary at the
# end can't miss one.
# ---------------------------------------------------------------------
RESULTS = []  # (status, section, name, detail)
SECTION = ["setup"]


def section(name):
    SECTION[0] = name
    print(f"\n== {name} " + "=" * max(0, 60 - len(name)))


def check(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    RESULTS.append((status, SECTION[0], name, detail))
    line = f"  [{status}] {name}"
    if detail and not ok:
        line += f"\n         -> {detail}"
    print(line)
    return ok


def note(name, detail=""):
    """Not a failure - something worth a human glance (e.g. a route this
    script doesn't know how to build a URL for yet)."""
    RESULTS.append(("NOTE", SECTION[0], name, detail))
    print(f"  [NOTE] {name}" + (f" - {detail}" if detail else ""))


# ---------------------------------------------------------------------
# SAFETY NET: fingerprint the real files before and after
# ---------------------------------------------------------------------
def real_data_files():
    files = [REPO_ROOT / "accounts.db", REPO_ROOT / "asados.db"]
    files += sorted((REPO_ROOT / "groups").glob("*.db")) if (REPO_ROOT / "groups").exists() else []
    return [f for f in files if f.exists()]


def fingerprint(paths):
    out = {}
    for p in paths:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        out[str(p)] = (p.stat().st_size, h)
    return out


# ---------------------------------------------------------------------
# BUILDING THE THROWAWAY SITE
# ---------------------------------------------------------------------
def build_throwaway_site():
    """Two groups (so isolation can be tested), each with an admin, and
    group A also gets a normal user (so admin-only can be tested).
    Uses the project's OWN creation code (manage_groups.create and
    accounts.create_member_account) rather than hand-written INSERTs,
    so this also exercises the real "new group" path."""
    from brasa.commands import groups as manage_groups
    from brasa.accounts import connect_existing, create_member_account, find_group_by_slug, group_db_path
    from werkzeug.security import generate_password_hash

    quiet = io.StringIO()  # manage_groups prints friendly messages; keep the report readable
    with contextlib.redirect_stdout(quiet):
        rc_a = manage_groups.create("grupo-a", "Grupo A", "admin_a", "pw-a", "Admin A")
        rc_b = manage_groups.create("grupo-b", "Grupo B", "admin_b", "pw-b", "Admin B")
    check("manage.py create-group works for two fresh groups", rc_a == 0 and rc_b == 0, quiet.getvalue())

    accounts_db = connect_existing("accounts.db")
    group_a = find_group_by_slug(accounts_db, "grupo-a")
    group_db = connect_existing(group_db_path("grupo-a"))
    _, normal_member_id = create_member_account(
        accounts_db, group_db, group_a["id"], "normal_a",
        generate_password_hash("pw-n"), "Normal A", "normal",
    )
    admin_a_member = group_db.execute("SELECT id FROM users WHERE username = 'admin_a'").fetchone()["id"]
    tokens = {r["slug"]: r["export_token"] for r in accounts_db.execute("SELECT slug, export_token FROM asado_groups")}
    group_db.close()
    accounts_db.close()
    return {"admin_a": admin_a_member, "normal_a": normal_member_id, "tokens": tokens}


def import_app(tmp):
    """Import app.py from INSIDE the temp folder, then pin its paths to
    absolute temp paths as well (point 2 of the header)."""
    sys.path.insert(0, str(REPO_ROOT))
    import app as app_module
    app_module.ACCOUNTS_DATABASE = os.path.join(tmp, "accounts.db")
    app_module.GROUPS_DIR = os.path.join(tmp, "groups")
    app_module.BACKUP_ROOT = os.path.join(tmp, "backups")
    app_module.app.config["TESTING"] = True
    # The Secure cookie flag is switched on by an env var (see CLAUDE.md);
    # the test client talks plain http, where a Secure cookie would never
    # be sent back and every login would silently "not stick".
    app_module.app.config["SESSION_COOKIE_SECURE"] = False
    for p in (app_module.ACCOUNTS_DATABASE, app_module.GROUPS_DIR, app_module.BACKUP_ROOT):
        if not os.path.abspath(p).startswith(os.path.abspath(tmp)):
            raise SystemExit(f"REFUSING TO RUN: {p} is outside the temp folder")
    return app_module


def settings_as_config():
    """
    The scoring settings of the site under test, shaped like config.py
    USED to be (TIPO_CARNE_WEIGHTS, COCCION_WEIGHTS, ..., calculate_points).

    Until the backoffice (Dec 2026) the weights were dictionaries in
    config.py and these checks read them from there. They now live in
    accounts.db (ajustes.py), so every check reads them from the
    THROWAWAY site's accounts.db instead - which also means the checks
    test whatever the settings say, not a copy typed into this file.
    `.puntos` is the ajustes.Puntos snapshot itself, for the calls that
    need it (asado_record.create/update). Read from whatever accounts.db
    app.py is currently pointed at (the temp one; see import_app()).
    """
    import types
    from brasa import ajustes
    from brasa import config
    from brasa.accounts import connect_existing
    conn = connect_existing(sys.modules["app"].ACCOUNTS_DATABASE)
    try:
        puntos = ajustes.cargar_puntos(conn)
    finally:
        conn.close()

    def activos(variable):
        return {c.nombre: c.peso for c in puntos.de(variable, incluir_retiradas=False)}

    return types.SimpleNamespace(
        puntos=puntos,
        TIPO_CARNE_WEIGHTS=activos("carne"),
        COCCION_WEIGHTS=activos("coccion"),
        SUPERFICIE_WEIGHTS=activos("superficie"),
        LOCAL_WEIGHTS=activos("local"),
        ROL_WEIGHTS=activos("rol"),
        CATEGORIAS_CON_DESPIECE=puntos.categorias_con_despiece,
        CORTES_VACUNO=config.CORTES_VACUNO,
        calculate_points=puntos.calcular_puntos,
        get_shared_weights=puntos.shared_weights,
    )


# ---------------------------------------------------------------------
# SMALL HTTP HELPERS
# ---------------------------------------------------------------------
def csrf(client):
    """The current session's CSRF token. login() calls session.clear(),
    which throws the old token away, so this always makes one cheap
    request first (any request runs ensure_csrf_token()) and then reads
    whatever the session holds now."""
    client.get("/login")
    with client.session_transaction() as s:
        return s["csrf_token"]


def login(client, username, password, next_url=None):
    client.get("/login")
    url = "/login" + (f"?next={next_url}" if next_url else "")
    return client.post(url, data={"username": username, "password": password, "csrf_token": csrf(client)})


def form_token(client):
    """The one-shot token /asado/new embeds in its form (see
    issue_form_token() in app.py). Read out of the rendered HTML, exactly
    as a browser would submit it."""
    html = client.get("/asado/new").get_data(as_text=True)
    m = re.search(r'name="form_token"\s+value="([^"]+)"', html) or re.search(r'value="([^"]+)"\s+name="form_token"', html)
    return m.group(1) if m else None


def url_for_rule(flask_app, rule, samples):
    """Builds a real URL for a route, filling <int:...> arguments from
    `samples`. Returns None if the route needs an argument we have no
    sample for - reported as a NOTE so a brand-new route shape gets
    noticed instead of silently skipped."""
    from flask import url_for
    args = {}
    for arg in rule.arguments:
        if arg not in samples:
            return None
        args[arg] = samples[arg]
    with flask_app.test_request_context():
        return url_for(rule.endpoint, **args)


@contextlib.contextmanager
def wrapped_today(iso_date):
    """Pretend today is `iso_date` for the Wrapped only (issue #39), by
    replacing wrapped.effective_today() for the duration - fixed in code,
    NOT through the WRAPPED_HOY environment switch (that one is tested on
    its own, with made-up environments, in section 17). The rest of the
    app keeps the real date. Works across threads, so it also covers the
    --browser server."""
    import datetime as dt
    from brasa import wrapped
    original = wrapped.effective_today
    fixed = dt.date.fromisoformat(iso_date)
    wrapped.effective_today = lambda environ=None: (fixed, False)
    try:
        yield
    finally:
        wrapped.effective_today = original


def is_login_redirect(resp):
    return resp.status_code == 302 and urlparse(resp.headers.get("Location", "")).path == "/login"


def group_db(tmp, slug):
    conn = sqlite3.connect(os.path.join(tmp, "groups", f"{slug}.db"))
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------
# THE FUNCTIONAL CHECKS
# ---------------------------------------------------------------------
def run_functional(app_module, tmp, ids):
    config = settings_as_config()
    flask_app = app_module.app
    rules = [r for r in flask_app.url_map.iter_rules()]

    # ---- 1. Every route except the known public ones needs a login ----
    section("1. every route is protected")
    anon = flask_app.test_client()
    token = csrf(anon)
    samples = {"asado_id": 1, "user_id": 1, "location_id": 1, "foto_id": 1, "member_id": 1}
    for rule in sorted(rules, key=lambda r: r.rule):
        if rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        url = url_for_rule(flask_app, rule, samples)
        if url is None:
            note(f"{rule.rule}", f"unknown argument(s) {sorted(rule.arguments)} - add a sample to this script")
            continue
        if "GET" in rule.methods:
            resp = anon.get(url)
        else:
            # WITH a valid CSRF token, so this tests the login check,
            # not the CSRF check (that one has its own test below).
            resp = anon.post(url, data={"csrf_token": token})
        if rule.endpoint.startswith("backoffice."):
            # The backoffice doesn't send anyone to the login page: for
            # anyone who isn't staff its addresses simply don't exist.
            check(f"anonymous {sorted(rule.methods - {'HEAD', 'OPTIONS'})[0]} {rule.rule} -> 404 (staff only)",
                  resp.status_code == 404, f"got {resp.status_code} - missing @staff_required?")
            continue
        check(f"anonymous {sorted(rule.methods - {'HEAD', 'OPTIONS'})[0]} {rule.rule} -> login page",
              is_login_redirect(resp), f"got {resp.status_code} - missing @login_required/@admin_required?")
    resp = anon.get("/export/base-asados.csv")
    check("export CSV with no token -> 403", resp.status_code == 403, f"got {resp.status_code}")
    resp = anon.get("/export/base-asados.csv?token=wrong")
    check("export CSV with a wrong token -> 403", resp.status_code == 403, f"got {resp.status_code}")

    # ---- 2. Login ----
    section("2. login")
    c = flask_app.test_client()
    resp = login(c, "admin_a", "not-the-password")
    check("wrong password is refused", resp.status_code == 200 and "incorrectos" in resp.get_data(as_text=True))
    resp = login(c, "ADMIN_A", "pw-a")
    check("username is case-insensitive (COLLATE NOCASE)", resp.status_code == 302, f"got {resp.status_code}")
    for evil in ("https://evil.example/x", "//evil.example/x", "/\\evil.example/x"):
        c = flask_app.test_client()
        resp = login(c, "admin_a", "pw-a", next_url=evil)
        loc = resp.headers.get("Location", "")
        check(f"?next={evil} does NOT leave the site", resp.status_code == 302 and "evil" not in loc, f"redirected to {loc}")
    c = flask_app.test_client()
    resp = login(c, "admin_a", "pw-a", next_url="/resumen")
    check("?next=/resumen (a real page) IS followed", resp.headers.get("Location", "").endswith("/resumen"))

    # ---- 3. CSRF ----
    section("3. CSRF")
    admin = flask_app.test_client()
    login(admin, "admin_a", "pw-a")
    resp = admin.post("/config/profile", data={"name": "Hacked"})
    check("logged-in POST with no csrf_token -> 400", resp.status_code == 400, f"got {resp.status_code}")
    resp = admin.post("/config/profile", data={"name": "Hacked", "csrf_token": "wrong"})
    check("logged-in POST with a wrong csrf_token -> 400", resp.status_code == 400, f"got {resp.status_code}")

    # ---- 4. Points ----
    # Category values are taken FROM config.py rather than typed here,
    # so renaming a category can't make this test quietly pass on stale
    # names - it always tests whatever config.py says today.
    section("4. points match config.py")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    other_carne = next(k for k in config.TIPO_CARNE_WEIGHTS if k != beef and config.TIPO_CARNE_WEIGHTS[k] < config.TIPO_CARNE_WEIGHTS[beef]) \
        if any(v < config.TIPO_CARNE_WEIGHTS[beef] for v in config.TIPO_CARNE_WEIGHTS.values()) \
        else next(k for k in config.TIPO_CARNE_WEIGHTS if k != beef)
    coccion = list(config.COCCION_WEIGHTS)[-1]
    superficie = list(config.SUPERFICIE_WEIGHTS)[0]
    local = list(config.LOCAL_WEIGHTS)[0]
    roles = list(config.ROL_WEIGHTS)
    corte = sorted(config.CORTES_VACUNO)[0]
    tipo_list = [beef, other_carne]
    for rol in roles:
        resp = admin.get("/api/points", query_string={
            "tipo_carne": tipo_list, "coccion": coccion, "superficie": superficie, "local": local, "rol": rol})
        expected = config.calculate_points(tipo_list, coccion, superficie, local, rol)
        got = resp.get_json()["points"] if resp.is_json else None
        check(f"/api/points == calculate_points() for rol={rol}", got == expected, f"api={got} config={expected}")

    # ---- 5. Creating an asado ----
    section("5. create an asado")
    payload = {
        "date": "2026-01-15", "nombre": "Smoke Test Asado", "description": "creado por smoke_test.py",
        "tipo_carne": tipo_list, "corte": [corte],
        "coccion": coccion, "superficie": superficie, "local": local,
        "location": "Calle Falsa 123", "latitude": "-33,45", "longitude": "-70,66",  # comma decimals on purpose
        "people": "2", "total_weight": "2,5",
        "participant_user_id": [str(ids["admin_a"]), str(ids["normal_a"])],
        "participant_rol": [roles[0], roles[-1]],
    }
    ftoken = form_token(admin)
    check("/asado/new renders a one-shot form_token", ftoken is not None)
    resp = admin.post("/asado/new", data={**payload, "csrf_token": csrf(admin), "form_token": ftoken})
    check("POST /asado/new redirects (saved)", resp.status_code == 302, f"got {resp.status_code}")

    db = group_db(tmp, "grupo-a")
    asado = db.execute("SELECT * FROM asados").fetchone()
    check("exactly one asado was created", db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)
    if asado is None:
        db.close()
        return
    asado_id = asado["id"]
    shared = config.get_shared_weights(tipo_list, coccion, superficie, local)
    check("comma decimals parsed (2,5 -> 2.5, -33,45 -> -33.45)",
          asado["total_weight"] == 2.5 and asado["latitude"] == -33.45, f"{asado['total_weight']}, {asado['latitude']}")
    check("frozen tipo_carne_weight is the MAX of the selected types",
          asado["tipo_carne_weight"] == shared["carne"], f"{asado['tipo_carne_weight']} vs {shared['carne']}")
    check("frozen coccion/superficie/local weights match config.py",
          (asado["coccion_weight"], asado["superficie_weight"], asado["local_weight"])
          == (shared["coccion"], shared["superficie"], shared["local"]))
    check("every selected Tipo de Carne stored with its OWN weight",
          sorted((r["tipo_carne"], r["tipo_carne_weight"]) for r in db.execute("SELECT * FROM asado_tipo_carne"))
          == sorted((t, config.TIPO_CARNE_WEIGHTS[t]) for t in tipo_list))
    check("the selected corte was stored", [r["corte"] for r in db.execute("SELECT corte FROM asado_cortes")] == [corte])
    for p in db.execute("SELECT * FROM participations"):
        expected = config.calculate_points(tipo_list, coccion, superficie, local, p["rol"])
        check(f"stored points for rol={p['rol']} == calculate_points()", p["points"] == expected, f"{p['points']} vs {expected}")
    check("activity log recorded the create",
          db.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'create'").fetchone()[0] == 1)
    check("automatic backup landed in backups/grupo-a/ (inside the temp folder)",
          any(Path(tmp, "backups", "grupo-a").glob("*.db")))

    # ---- 6. Duplicates ----
    section("6. double-submit and duplicate participants")
    resp = admin.post("/asado/new", data={**payload, "csrf_token": csrf(admin), "form_token": ftoken})
    check("replaying the SAME form (spent form_token) creates nothing",
          db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)
    dup = {**payload, "participant_user_id": [str(ids["admin_a"])] * 2}
    admin.post("/asado/new", data={**dup, "csrf_token": csrf(admin), "form_token": form_token(admin)})
    check("the same user twice among participants is refused",
          db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)

    # ---- 7. Every page renders ----
    section("7. every page renders for a logged-in user")
    samples = {"asado_id": asado_id, "user_id": ids["admin_a"], "member_id": ids["normal_a"]}
    # Routes that only REDIRECT somewhere else (issue #34: the old profile
    # address now forwards to /perfil). Checked for the redirect instead.
    redirect_only = {"user_profile"}
    for rule in sorted(rules, key=lambda r: r.rule):
        if "GET" not in rule.methods or rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        if rule.endpoint.startswith("backoffice."):
            continue  # staff-only: rendered by section 16 once admin_a is made staff
        url = url_for_rule(flask_app, rule, samples)
        if url is None:
            note(f"{rule.rule}", f"no sample for {sorted(rule.arguments)} - add one to this script")
            continue
        if rule.endpoint in redirect_only:
            resp = admin.get(url)
            check(f"GET {url} -> redirects to the profile", resp.status_code == 302
                  and "/perfil" in resp.headers.get("Location", ""), f"got {resp.status_code}")
            continue
        if rule.endpoint == "wrapped_page":
            # /wrapped only renders inside its 30-day window (the rest of
            # the year it redirects home - tested in section 17). Render
            # it here on a date that's inside one, via the same
            # WRAPPED_HOY switch a developer uses.
            with wrapped_today("2026-12-28"):
                resp = admin.get(url)
        else:
            resp = admin.get(url)
        check(f"GET {url} -> 200", resp.status_code == 200, f"got {resp.status_code}")
    csv_text = admin.get("/base-asados/csv").get_data(as_text=True)
    check("Base de Asados CSV contains the asado", "Smoke Test Asado" in csv_text)
    check("CSV starts with a UTF-8 BOM (Excel on Windows)", csv_text.startswith("﻿"))

    # ---- 8. Group isolation ----
    section("8. group isolation")
    other = flask_app.test_client()
    login(other, "admin_b", "pw-b")
    check("group B's home page doesn't show group A's asado",
          "Smoke Test Asado" not in other.get("/").get_data(as_text=True))
    check(f"group B gets 404 for group A's /asado/{asado_id}", other.get(f"/asado/{asado_id}").status_code == 404)
    check("group B's CSV doesn't contain group A's asado",
          "Smoke Test Asado" not in other.get("/base-asados/csv").get_data(as_text=True))
    resp = anon.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-a']}")
    check("group A's export token -> group A's data", resp.status_code == 200 and "Smoke Test Asado" in resp.get_data(as_text=True))
    resp = anon.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-b']}")
    check("group B's export token -> NOT group A's data", resp.status_code == 200 and "Smoke Test Asado" not in resp.get_data(as_text=True))
    # A logged-in user of A using B's token: the route must SWITCH groups
    # (use_group() closing A's connection), not keep serving A's file.
    resp = admin.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-b']}")
    check("logged into A + B's token -> B's data (use_group switches)", "Smoke Test Asado" not in resp.get_data(as_text=True))

    # ---- 9. Permissions ----
    section("9. edit is open, delete is admin-only")
    normal = flask_app.test_client()
    login(normal, "normal_a", "pw-n")
    resp = normal.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(normal)})
    check("normal user cannot delete an asado (403)", resp.status_code == 403, f"got {resp.status_code}")
    resp = normal.post("/config/users/create", data={"csrf_token": csrf(normal), "username": "x", "password": "x", "name": "x"})
    check("normal user cannot create accounts (403)", resp.status_code == 403, f"got {resp.status_code}")
    resp = normal.post(f"/asado/{asado_id}/edit", data={**payload, "nombre": "Smoke Test Editado", "csrf_token": csrf(normal)})
    db.commit()  # end our read snapshot so we see the app's write
    renamed = db.execute("SELECT nombre FROM asados WHERE id = ?", (asado_id,)).fetchone()
    check("normal user CAN edit any asado", resp.status_code == 302 and renamed and renamed["nombre"] == "Smoke Test Editado")
    check("activity log recorded the edit, with the changed field",
          db.execute("SELECT COUNT(*) FROM activity_log_changes").fetchone()[0] >= 1)

    resp = admin.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(admin)})
    check("admin can delete it (and its child rows don't cause a 500)", resp.status_code == 302, f"got {resp.status_code}")
    from brasa import asado_record
    for table in ("asados",) + asado_record.CHILD_TABLES:
        n = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        check(f"{table} is empty after the delete", n == 0, f"{n} row(s) left")
    db.close()


# ---------------------------------------------------------------------
# asado_record.py, tested DIRECTLY - no HTTP, no login, no HTML scraping
# ---------------------------------------------------------------------
def run_record_module(app_module, tmp, ids):
    """The asado record module (2.1.0) is the one place an asado is
    saved, so its rules are tested here at its own interface - the
    same calls the routes and the seed script make."""
    import sqlite3
    config = settings_as_config()
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing

    section("10. asado_record module (no HTTP)")

    # --- CHILD_TABLES must match schema.sql. A new child table of
    # asados that isn't listed would make delete() hit a foreign-key
    # error (a 500 for the admin) - this catches it at test time.
    ref = sqlite3.connect(":memory:")
    ref.executescript((REPO_ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
    children = set()
    for (t,) in ref.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for fk in ref.execute(f"PRAGMA foreign_key_list({t})"):
            # fk: (id, seq, table, from, to, on_update, on_delete, match)
            if fk[2] == "asados" and fk[6] not in ("SET NULL", "CASCADE"):
                children.add(t)
    ref.close()
    check("CHILD_TABLES lists exactly schema.sql's child tables of asados",
          children == set(ar.CHILD_TABLES), f"schema says {sorted(children)}, CHILD_TABLES says {sorted(ar.CHILD_TABLES)}")

    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def good(**kw):
        d = dict(date="2026-05-01", nombre="Directo", tipos_carne=[beef],
                 coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
                 local=list(config.LOCAL_WEIGHTS)[0], cortes=[sorted(config.CORTES_VACUNO)[0]],
                 participants=[(ids["admin_a"], roles[0]), ("", roles[1]), (str(ids["normal_a"]), roles[-1])])
        d.update(kw)
        return ar.AsadoInput(**d)

    def counts():
        return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("asados", "activity_log", "locations") + ar.CHILD_TABLES}

    asado_id = ar.create(db, good(), actor, config.puntos)
    p = {r["user_id"]: r["points"] for r in db.execute("SELECT * FROM participations WHERE asado_id = ?", (asado_id,))}
    check("create(): blank row skipped, both members saved", set(p) == {ids["admin_a"], ids["normal_a"]}, str(p))
    check("create(): points == config.calculate_points()",
          p.get(ids["admin_a"]) == config.calculate_points([beef], good().coccion, good().superficie, good().local, roles[0]))

    # Every rule refuses the asado AND writes nothing.
    refused = [
        ("no nombre", good(nombre="  ")),
        ("bad date", good(date="22/10/2026")),
        ("no Tipo de Carne", good(tipos_carne=[])),
        ("unknown Tipo de Carne", good(tipos_carne=["Dinosaurio"])),
        ("unknown Cocción", good(coccion="Microondas")),
        ("unknown corte (with beef)", good(cortes=["Corte Inventado"])),
        ("non-numeric participant", good(participants=[("abc", roles[0])])),
        ("unknown Rol", good(participants=[(ids["admin_a"], "Mirón")])),
        ("same member twice", good(participants=[(ids["admin_a"], roles[0]), (ids["admin_a"], roles[1])])),
    ]
    for label, data in refused:
        before = counts()
        try:
            ar.create(db, data, actor, config.puntos)
            ok, why = False, "was accepted"
        except ar.AsadoInvalid as e:
            ok, why = counts() == before, f"refused ({e}) but rows changed"
        check(f"create() refuses: {label} (nothing written)", ok, why)
    check("a cut on a non-beef asado is DROPPED, not refused",
          not db.execute("SELECT 1 FROM asado_cortes WHERE asado_id = ?",
                         (ar.create(db, good(tipos_carne=[next(t for t in config.TIPO_CARNE_WEIGHTS if t != beef)],
                                             cortes=["Corte Inventado"]), actor, config.puntos),)).fetchone())

    # update(): replaces wholesale, refuses cleanly, 404s.
    ar.update(db, asado_id, good(nombre="Directo editado", participants=[(ids["normal_a"], roles[0])]), actor, config.puntos)
    rows = db.execute("SELECT user_id, rol FROM participations WHERE asado_id = ?", (asado_id,)).fetchall()
    check("update(): participants replaced wholesale", [tuple(r) for r in rows] == [(ids["normal_a"], roles[0])], str([tuple(r) for r in rows]))
    before = counts()
    try:
        ar.update(db, asado_id, good(nombre=""), actor, config.puntos)
        check("update() refuses invalid data", False, "was accepted")
    except ar.AsadoInvalid:
        still = db.execute("SELECT nombre FROM asados WHERE id = ?", (asado_id,)).fetchone()["nombre"]
        check("update() refuses invalid data, asado left as it was", counts() == before and still == "Directo editado", still)
    for fn, label in ((lambda: ar.update(db, 99999, good(), actor, config.puntos), "update"), (lambda: ar.delete(db, 99999, actor), "delete")):
        try:
            fn()
            check(f"{label}() of a missing asado raises AsadoNotFound", False, "no error")
        except ar.AsadoNotFound:
            check(f"{label}() of a missing asado raises AsadoNotFound", True)

    ar.delete(db, asado_id, actor)
    left = {t: db.execute(f"SELECT COUNT(*) FROM {t} WHERE asado_id = ?", (asado_id,)).fetchone()[0] for t in ar.CHILD_TABLES}
    check("delete(): no child rows left behind", not any(left.values()), str(left))
    db.close()

    # The new rules reach the web form too: a friendly error, not a 400.
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "admin_a", "pw-a")
    resp = c.post("/asado/new", data={"csrf_token": csrf(c), "form_token": form_token(c),
                                      "date": "2026-05-02", "tipo_carne": beef})
    check("form with no nombre -> friendly error redirect (was a bare 400)",
          resp.status_code == 302 and "error=" in resp.headers.get("Location", ""), f"got {resp.status_code}")

    # The seed script saves through the module: real child rows + log.
    from brasa.commands import seed as seed_random_asados
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        seed_random_asados.seed_random_asados("grupo-b", 5)
    gb = connect_existing(os.path.join(tmp, "groups", "grupo-b.db"))
    n_asados = gb.execute("SELECT COUNT(*) FROM asados").fetchone()[0]
    n_logs = gb.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'create'").fetchone()[0]
    gb.close()
    check("manage.py seed saves through asado_record (5 asados, 5 log entries)",
          n_asados == 5 and n_logs == 5, f"{n_asados} asados, {n_logs} log entries; output: {quiet.getvalue()[:200]}")


# ---------------------------------------------------------------------
# PLANNED vs CONFIRMED asados (issue #17, GLOSSARY.md,
# docs/adr/0001-planned-asados-score-on-confirmation.md)
# ---------------------------------------------------------------------
def run_planned(app_module, tmp, ids):
    """The rule: an asado last saved on or after its date is Confirmado,
    otherwise Planificado; only confirmed asados count anywhere points
    are added up. Tested at the module (the rule itself), then over HTTP
    (what every page shows, and confirming), then the migration."""
    import datetime as dt
    config = settings_as_config()
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing

    section("11. planned vs confirmed asados (issue #17)")
    today = ar.today()
    past, future = today - dt.timedelta(days=3), today + dt.timedelta(days=30)
    iso = lambda d: d.isoformat()

    # --- the rule itself, with a fixed "today" ---
    fixed = dt.date(2026, 6, 15)
    check("status_for(): a date before today -> confirmado", ar.status_for("2026-06-14", fixed) == ar.CONFIRMADO)
    check("status_for(): TODAY counts as arrived -> confirmado", ar.status_for("2026-06-15", fixed) == ar.CONFIRMADO)
    check("status_for(): a date after today -> planificado", ar.status_for("2026-06-16", fixed) == ar.PLANIFICADO)
    check("estado(): planned + date still ahead -> planificado",
          ar.estado(ar.PLANIFICADO, "2026-06-16", fixed) == ar.PLANIFICADO)
    check("estado(): planned + date arrived -> por_confirmar",
          ar.estado(ar.PLANIFICADO, "2026-06-15", fixed) == ar.POR_CONFIRMAR)
    check("estado(): confirmed stays confirmado whatever the date",
          ar.estado(ar.CONFIRMADO, "2026-06-20", fixed) == ar.CONFIRMADO)
    check("today() is a date in the group's time zone", isinstance(today, dt.date), str(ar.GROUP_TIMEZONE))

    # --- module: create / update transitions ---
    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def data(day, **kw):
        d = dict(date=iso(day), nombre="Plan directo", tipos_carne=[beef],
                 coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
                 local=list(config.LOCAL_WEIGHTS)[0], participants=[(ids["admin_a"], roles[0])])
        d.update(kw)
        return ar.AsadoInput(**d)

    def status(asado_id):
        return db.execute("SELECT status FROM asados WHERE id = ?", (asado_id,)).fetchone()["status"]

    a_past = ar.create(db, data(past), actor, config.puntos)
    a_today = ar.create(db, data(today), actor, config.puntos)
    a_future = ar.create(db, data(future), actor, config.puntos)
    check("create() dated in the past -> confirmado", status(a_past) == ar.CONFIRMADO)
    check("create() dated today -> confirmado", status(a_today) == ar.CONFIRMADO)
    check("create() dated in the future -> planificado", status(a_future) == ar.PLANIFICADO)
    check("update() of a planned asado, date still ahead -> stays planificado",
          ar.update(db, a_future, data(future, nombre="Plan movido"), actor, config.puntos) == (ar.PLANIFICADO, ar.PLANIFICADO)
          and status(a_future) == ar.PLANIFICADO)
    check("update() of a confirmed asado to a FUTURE date -> planificado again",
          ar.update(db, a_past, data(future), actor, config.puntos) == (ar.CONFIRMADO, ar.PLANIFICADO)
          and status(a_past) == ar.PLANIFICADO)
    # Time passes: the planned asado's date is now behind us. Simulated
    # by moving the stored date back (as if the calendar had moved on).
    db.execute("UPDATE asados SET date = ? WHERE id = ?", (iso(past), a_future))
    db.commit()
    check("update() of a planned asado whose date has come -> CONFIRMS it",
          ar.update(db, a_future, data(past), actor, config.puntos) == (ar.PLANIFICADO, ar.CONFIRMADO)
          and status(a_future) == ar.CONFIRMADO)
    est = db.execute("""SELECT c.old_value, c.new_value FROM activity_log_changes c
                        JOIN activity_log l ON l.id = c.log_id
                        WHERE l.asado_id = ? AND c.field_label = 'Estado' ORDER BY c.id DESC""", (a_future,)).fetchone()
    check("the confirmation is in the activity log as Estado: Planificado -> Confirmado",
          est is not None and (est["old_value"], est["new_value"]) == ("Planificado", "Confirmado"), str(est and tuple(est)))
    for a in (a_past, a_today, a_future):
        ar.delete(db, a, actor)
    db.close()

    # --- HTTP: a planned asado counts NOWHERE that adds things up ---
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "admin_a", "pw-a")
    gdb = group_db(tmp, "grupo-a")
    # A confirmed asado first, so the totals being compared aren't zero.
    form = {
        "nombre": "Asado Real Smoke", "date": iso(past), "tipo_carne": beef,
        "coccion": list(config.COCCION_WEIGHTS)[0], "superficie": list(config.SUPERFICIE_WEIGHTS)[0],
        "local": list(config.LOCAL_WEIGHTS)[0],
        "participant_user_id": [str(ids["admin_a"]), str(ids["normal_a"])], "participant_rol": [roles[0], roles[-1]],
    }
    c.post("/asado/new", data={**form, "csrf_token": csrf(c), "form_token": form_token(c)})

    def snapshot():
        """Everything that adds up points or counts asados."""
        profile = c.get("/perfil").get_data(as_text=True)  # admin_a's own profile (issue #34)
        gdb.commit()  # end any read snapshot so we see the app's writes
        return {
            "summary": [tuple(sorted(r.items())) for r in app_module.build_group_summary(gdb)["participants"]],
            "summary_counts": (app_module.build_group_summary(gdb)["total_asados"],
                               app_module.build_group_summary(gdb)["earliest_date"]),
            "ranking": app_module.build_ranking(gdb, app_module.standings.ALL_TIME),
            "monthly": app_module.build_user_monthly_chart_data(gdb, ids["admin_a"]),
            # The profile's points band (#34): asados, points, a cargo del
            # fuego, position pill - all must ignore a planned asado.
            "profile_tiles": re.findall(r'(?:profile-points-num|profile-points-total|profile-pill-position)">\s*([^<]+?)\s*<', profile),
            "resumen": c.get("/resumen").get_data(as_text=True),
            "csv": c.get("/base-asados/csv").get_data(as_text=True),
        }

    gdb.row_factory = sqlite3.Row
    before = snapshot()
    check("the profile's points band was actually read (else the comparison below proves nothing)",
          len(before["profile_tiles"]) == 4, str(before["profile_tiles"]))
    resp = c.post("/asado/new", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                      "csrf_token": csrf(c), "form_token": form_token(c)})
    gdb.commit()
    planned = gdb.execute("SELECT * FROM asados WHERE nombre = 'Asado Futuro Smoke'").fetchone()
    check("POST /asado/new with a future date saves it as planificado",
          planned is not None and planned["status"] == ar.PLANIFICADO)
    check("...and the redirect says it was planned",
          "planificado" in unquote(resp.headers.get("Location", "")).lower(), resp.headers.get("Location", ""))
    after = snapshot()
    for key in before:
        check(f"a planned asado changes nothing in: {key}", before[key] == after[key])
    check("the CSV export leaves the planned asado out", "Asado Futuro Smoke" not in after["csv"])
    home = c.get("/").get_data(as_text=True)
    check("home list shows it, labelled Planificado", "Asado Futuro Smoke" in home and "estado-planificado" in home)
    check("home marks its points as an estimate", "puntos estimados" in home and "points-estimated" in home)
    base = c.get("/base-asados").get_data(as_text=True)
    check("Base de Asados lists it with Estado = Planificado", "Asado Futuro Smoke" in base and ">Planificado<" in base)
    page = c.get(f"/asado/{planned['id']}").get_data(as_text=True)
    check("its page explains it's planned and shows 'Puntos estimados'",
          "planificado" in page and "Puntos estimados" in page)
    check("its edit form's button reads 'Guardar Cambios' (date still ahead)",
          re.search(r'id="asado-submit"[^>]*>\s*Guardar Cambios', page) is not None)

    # A tampered form can't confirm early: status is never read from it.
    c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                                 "status": "confirmado", "csrf_token": csrf(c)})
    gdb.commit()
    check("a submitted status=confirmado field is ignored (still planificado)",
          gdb.execute("SELECT status FROM asados WHERE id = ?", (planned["id"],)).fetchone()["status"] == ar.PLANIFICADO)

    # --- time passes: it becomes "por confirmar" ---
    gdb.execute("UPDATE asados SET date = ? WHERE id = ?", (iso(past), planned["id"]))
    gdb.commit()
    home = c.get("/").get_data(as_text=True)
    check("home names it at the top: '1 asado espera confirmación'",
          "1 asado espera confirmación" in home and "estado-por-confirmar" in home)
    page = c.get(f"/asado/{planned['id']}").get_data(as_text=True)
    view_part = page.split('id="asado-edit"')[0]  # the read-only half, above the hidden form
    check("its page offers 'Confirmar asado' instead of 'Editar'",
          "Confirmar asado</button>" in view_part and "Editar</button>" not in view_part)
    check("its edit form's button reads 'Confirmar Asado'",
          re.search(r'id="asado-submit"[^>]*>\s*Confirmar Asado', page) is not None)
    # Every total, compared - including the profile's monthly chart, whose
    # range only runs up to the current month: only now, dated in the
    # past, would a leak into it actually show.
    waiting = snapshot()
    for key in before:
        check(f"still counts nowhere while por confirmar: {key}", waiting[key] == before[key])

    backups_before = len(list(Path(tmp, "backups", "grupo-a").glob("*.db")))
    resp = c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(past),
                                                        "csrf_token": csrf(c)})
    gdb.commit()
    check("saving it now CONFIRMS it", gdb.execute("SELECT status FROM asados WHERE id = ?",
                                                    (planned["id"],)).fetchone()["status"] == ar.CONFIRMADO)
    check("...with the message 'Asado confirmado'", "confirmado" in unquote(resp.headers.get("Location", "")).lower())
    check("...and an automatic backup",
          len(list(Path(tmp, "backups", "grupo-a").glob("*.db"))) > backups_before)
    now = snapshot()
    check("once confirmed it COUNTS: the summary totals changed", now["summary"] != before["summary"])
    check("...and it's in the CSV export", "Asado Futuro Smoke" in now["csv"])
    check("/actividad shows 'confirmó el asado'", "confirmó el asado" in c.get("/actividad").get_data(as_text=True))
    check("home no longer lists anything waiting for confirmation",
          "espera confirmación" not in c.get("/").get_data(as_text=True))

    # --- and back: a confirmed asado moved to the future is planned again ---
    resp = c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                                        "csrf_token": csrf(c)})
    gdb.commit()
    check("editing a confirmed asado to a future date -> planificado again",
          gdb.execute("SELECT status FROM asados WHERE id = ?", (planned["id"],)).fetchone()["status"] == ar.PLANIFICADO)
    check("...and it stops counting", snapshot()["summary"] == before["summary"])
    gdb.close()

    # --- the migration, on a database shaped like before this feature ---
    section("12. migration 004 (asados.status)")
    from migrations import m004_add_asado_status as mig
    schema = (REPO_ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    old_schema = re.sub(r",\s*--[^\n]*\n(\s*--[^\n]*\n)*\s*status TEXT NOT NULL[^\n]*\n", "\n", schema, count=1)
    check("built an old-shaped schema (no status column) for the test", "status TEXT" not in old_schema)
    path = os.path.join(tmp, "old_shape.db")
    conn = sqlite3.connect(path)
    conn.executescript(old_schema)
    for i, day in enumerate((past, today, future)):
        conn.execute("""INSERT INTO asados (date, nombre, coccion, superficie, local)
                        VALUES (?, ?, 'x', 'x', 'x')""", (iso(day), f"Viejo {i}"))
    conn.commit()
    conn.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc1 = mig.main(path)
    conn = sqlite3.connect(path)
    got = dict(conn.execute("SELECT nombre, status FROM asados").fetchall())
    conn.close()
    check("migration exits OK", rc1 == 0, quiet.getvalue()[-400:])
    check("past and today -> confirmado, future -> planificado",
          got == {"Viejo 0": "confirmado", "Viejo 1": "confirmado", "Viejo 2": "planificado"}, str(got))
    # A member confirmed nothing, but say the app had changed a status:
    # a re-run must never touch what the app owns now.
    conn = sqlite3.connect(path)
    conn.execute("UPDATE asados SET status = 'confirmado' WHERE nombre = 'Viejo 2'")
    conn.commit()
    conn.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc2 = mig.main(path)
    conn = sqlite3.connect(path)
    v2 = conn.execute("SELECT status FROM asados WHERE nombre = 'Viejo 2'").fetchone()[0]
    conn.close()
    check("running it again is a no-op ('already present')", rc2 == 0 and "already present" in quiet.getvalue())
    check("...and never re-marks statuses the app has since set", v2 == "confirmado", v2)


# ---------------------------------------------------------------------
# THE HOME PAGE'S CALENDAR (issue #5)
# ---------------------------------------------------------------------
def run_calendar(app_module, tmp, ids):
    """Month grid (Monday first), ?mes= navigation that never errors,
    each asado on its day linking to its page, the "+" that starts a new
    asado on that day, and the month and the list's filters carrying
    each other along."""
    import datetime as dt
    config = settings_as_config()
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing

    section("13. calendar on the home page (issue #5)")
    today = ar.today()

    # --- parse_mes(): never raises, bad input -> this month ---
    check("parse_mes('2026-01') -> (2026, 1)", app_module.parse_mes("2026-01") == (2026, 1))
    for bad in ("", None, "2026-13", "2026-00", "2026-1", "abc", "99999-01", "0001-05", "2026-01x", "<script>"):
        check(f"parse_mes({bad!r}) -> the current month", app_module.parse_mes(bad) == (today.year, today.month))

    # --- the grid's shape ---
    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def mk(nombre, day):
        return ar.create(db, ar.AsadoInput(
            date=day, nombre=nombre, tipos_carne=[beef],
            coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
            local=list(config.LOCAL_WEIGHTS)[0], participants=[(ids["admin_a"], roles[0])]), actor, config.puntos)

    in_jan = mk("Cal Enero Quince", "2026-01-15")
    in_dec = mk("Cal Fin De Anio", "2025-12-31")   # shown in January's first row, dimmed
    future_day = (today + dt.timedelta(days=40))
    planned = mk("Cal Planificado", future_day.isoformat())
    db.row_factory = sqlite3.Row

    cal = app_module.build_calendar(db, (2026, 1))
    days = [d for week in cal["weeks"] for d in week]
    check("every week has 7 days", all(len(w) == 7 for w in cal["weeks"]))
    check("weeks start on MONDAY", all(dt.date.fromisoformat(w[0]["date"]).weekday() == 0 for w in cal["weeks"]))
    check("every day of January is in the grid, in order",
          [d["day"] for d in days if d["in_month"]] == list(range(1, 32)))
    check("prev/next across the year boundary: 2026-01 -> 2025-12 / 2026-02",
          (cal["prev_mes"], cal["next_mes"]) == ("2025-12", "2026-02"))
    dec = app_module.build_calendar(db, (2026, 12))
    check("prev/next across the year boundary: 2026-12 -> 2026-11 / 2027-01",
          (dec["prev_mes"], dec["next_mes"]) == ("2026-11", "2027-01"))
    check("the month's title is in Spanish", cal["title"] == "Enero 2026", cal["title"])
    on_15 = next(d for d in days if d["date"] == "2026-01-15")
    check("an asado appears on its own day", [a["id"] for a in on_15["asados"]] == [in_jan])
    check("each asado carries its participants (for the dots)",
          [p["user_id"] for p in on_15["asados"][0]["participants"]] == [ids["admin_a"]])
    check("year stepper links: same month, a year away",
          (cal["prev_year_mes"], cal["next_year_mes"]) == ("2025-01", "2027-01"))
    on_31 = next(d for d in days if d["date"] == "2025-12-31")
    check("an asado on a neighbouring month's day shows there too (dimmed day)",
          not on_31["in_month"] and [a["id"] for a in on_31["asados"]] == [in_dec])
    check("the phone list (agenda) has only THIS month's asados",
          [a["id"] for a in cal["agenda"]] == [in_jan], str(cal["agenda"]))
    check("agenda labels read like 'Jue 15'", cal["agenda"] and cal["agenda"][0]["label"] == "Jue 15", str(cal["agenda"][:1]))
    db.close()

    # --- over HTTP ---
    c = app_module.app.test_client()
    login(c, "admin_a", "pw-a")
    home = c.get("/?mes=2026-01").get_data(as_text=True)
    check("GET /?mes=2026-01 -> the January calendar", 'data-mes="2026-01"' in home
          and ">Enero</span>" in home and ">2026</span>" in home)
    check("the calendar starts OPEN and can be folded (<details open>)",
          re.search(r'<details class="calendar" id="calendario"[^>]*\bopen>', home) is not None)
    check("calendar sits after Resumen del Grupo and before Listado de Asados",
          home.find(">Resumen del Grupo</h2>") < home.find('id="calendario"') < home.find(">Listado de Asados</h2>"))
    cell = re.search(r'data-date="2026-01-15".*?</td>', home, re.S)
    check("the 15th's cell links its asado to the asado's page",
          cell is not None and f'href="/asado/{in_jan}"' in cell.group(0) and "Cal Enero Quince" in cell.group(0))
    check("the 15th's cell has a '+' to /asado/new?date=2026-01-15",
          cell is not None and 'href="/asado/new?date=2026-01-15"' in cell.group(0))
    color = app_module.get_user_color(ids["admin_a"])
    check("the asado shows a dot in its participant's colour",
          cell is not None and f'class="calendar-dot" style="background-color: {color}"' in cell.group(0))
    check("the dots come BEFORE the name, inside its two-line box",
          cell is not None and re.search(r'class="calendar-asado-name"><span class="calendar-dots">.*?</span>\s*</span>Cal Enero Quince', cell.group(0), re.S) is not None)
    check("...and the participant's NAME as text (a dot never stands alone)",
          cell is not None and "Participantes: Admin A" in cell.group(0))
    check("the first column header is 'Lun'", re.search(r"<thead>\s*<tr>\s*<th[^>]*>Lun<", home) is not None)
    # "xss-probe" can only reach the page by being echoed from the URL
    # (the page has <script> tags of its own, so "<script>" can't be the test).
    for bad in ("2026-13", "%3Cb%3Exss-probe%3C/b%3E", "abc"):
        resp = c.get(f"/?mes={bad}")
        body = resp.get_data(as_text=True)
        check(f"GET /?mes={bad} -> 200, this month, nothing echoed",
              resp.status_code == 200 and f'data-mes="{today.year:04d}-{today.month:02d}"' in body
              and "xss-probe" not in body)
    now = c.get("/").get_data(as_text=True)
    check("no ?mes -> the current month, with today marked aria-current",
          f'data-date="{today.isoformat()}" aria-current="date"' in now)
    check("no ?mes -> no 'Hoy' button (already on this month)", "calendar-today-link" not in now)
    check("another month -> a 'Hoy' button", "calendar-today-link" in home)

    # --- the month and the list's filters carry each other ---
    uid = ids["admin_a"]
    page = c.get(f"/?mes=2026-01&user_id={uid}&year=2026").get_data(as_text=True)
    prev_link = re.search(r'href="([^"]*mes=2025-12[^"]*)"', page)
    check("the month arrows keep the list's filters",
          prev_link is not None and f"user_id={uid}" in prev_link.group(1) and "year=2026" in prev_link.group(1),
          prev_link.group(1) if prev_link else "no prev link")
    check("the arrows land on the calendar (#calendario)", prev_link is not None and prev_link.group(1).endswith("#calendario"))
    # The separate YEAR stepper: the same month, a year away.
    check("the year arrows go to the same month a year back / ahead",
          re.search(r'href="[^"]*mes=2025-01[^"]*"', page) is not None
          and re.search(r'href="[^"]*mes=2027-01[^"]*"', page) is not None)
    check("the filter form keeps the month (hidden mes=2026-01)",
          '<input type="hidden" name="mes" value="2026-01">' in page)
    check("without ?mes the filter form adds nothing (URLs as before)",
          'name="mes"' not in c.get(f"/?user_id={uid}").get_data(as_text=True))

    # --- planned asados in the calendar (issue #17) ---
    pm = f"{future_day.year:04d}-{future_day.month:02d}"
    page = c.get(f"/?mes={pm}").get_data(as_text=True)
    cell = re.search(rf'data-date="{future_day.isoformat()}".*?</td>', page, re.S)
    check("a planned asado is dashed AND labelled 'Planificado' in its day",
          cell is not None and "calendar-asado-planned" in cell.group(0) and "Planificado" in cell.group(0))

    # --- the "+" prefill ---
    form = c.get("/asado/new?date=2026-01-15").get_data(as_text=True)
    check("/asado/new?date=2026-01-15 starts the form on that date",
          re.search(r'id="date" name="date" value="2026-01-15"', form) is not None)
    for bad in ("2026-02-30", "%3Cscript%3Ealert(1)%3C/script%3E", "manana"):
        form = c.get(f"/asado/new?date={bad}").get_data(as_text=True)
        check(f"/asado/new?date={bad} is ignored (empty date, nothing echoed)",
              re.search(r'id="date" name="date" value=""', form) is not None and "alert(1)" not in form)
    form = c.get(f"/asado/new?date={future_day.isoformat()}").get_data(as_text=True)
    check("a future date from the '+' starts with the 'Planificar Asado' button",
          re.search(r'id="asado-submit"[^>]*>\s*Planificar Asado', form) is not None)

    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    for a in (in_jan, in_dec, planned):
        ar.delete(db, a, actor)
    db.close()


# ---------------------------------------------------------------------
# 14. PHOTOS (issue #28) - against a FAKE Cloudinary: a throwaway
# cloudinary.txt, and fotos._http replaced so no request ever leaves
# this machine. What's tested is OUR side: signing, checking what the
# browser claims it uploaded, the database rows, who may delete, the
# activity log, and that an edit never touches photos.
# ---------------------------------------------------------------------
def run_fotos(app_module, tmp, ids):
    config = settings_as_config()
    from brasa import fotos
    from brasa import asado_record as ar
    section("14. photos (issue #28)")
    flask_app = app_module.app

    secret = "smoke-test-secret"
    cfg_path = os.path.join(tmp, "cloudinary-smoke.txt")
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write("# throwaway, smoke test only\ncloud_name = smoke\napi_key = 123456\napi_secret = " + secret + "\n")
    original_config_file, original_http = fotos.CONFIG_FILE, fotos._http
    fotos.CONFIG_FILE = cfg_path
    calls = []

    def fake_http(request, timeout=15):
        calls.append(request.full_url)
        return {"result": "ok"}
    fotos._http = fake_http

    def fake_upload(slug, w=800, h=600):
        """What the browser sends after a real upload: Cloudinary's reply,
        signed with the account secret over public_id + version."""
        public_id = f"{fotos.folder_for(slug)}/{secrets.token_hex(12)}"
        version = "1764350000"
        signature = fotos.sign({"public_id": public_id, "version": version}, secret)
        return f"{public_id}|{version}|{signature}|{w}|{h}"

    gdb = group_db(tmp, "grupo-a")

    def count(sql, *args):
        gdb.commit()  # end any read snapshot so the app's writes are visible
        return gdb.execute(sql, args).fetchone()[0]

    try:
        admin = flask_app.test_client()
        login(admin, "admin_a", "pw-a")
        normal = flask_app.test_client()
        login(normal, "normal_a", "pw-n")

        # --- the signature endpoint ---
        check("POST /fotos/firma without a CSRF token is refused (400)",
              admin.post("/fotos/firma").status_code == 400)
        resp = admin.post("/fotos/firma", data={"csrf_token": csrf(admin)})
        params = resp.get_json() or {}
        signed = {k: params.get(k) for k in ("public_id", "timestamp", "transformation")}
        check("/fotos/firma returns a signature that matches its parameters",
              resp.status_code == 200 and params.get("signature") == fotos.sign(signed, secret))
        check("...for a photo name inside this group's folder",
              str(params.get("public_id", "")).startswith(fotos.folder_for("grupo-a") + "/"))
        check("...with the 2000px incoming transformation signed in",
              params.get("transformation") == fotos.INCOMING_TRANSFORMATION)
        check("...and never the secret itself", secret not in resp.get_data(as_text=True))

        # --- creating an asado with photos ---
        base_form = {
            "date": "2026-03-01", "tipo_carne": list(config.TIPO_CARNE_WEIGHTS)[0],
            "coccion": list(config.COCCION_WEIGHTS)[0], "superficie": list(config.SUPERFICIE_WEIGHTS)[0],
            "local": list(config.LOCAL_WEIGHTS)[0],
            "participant_user_id": [str(ids["admin_a"])], "participant_rol": [list(config.ROL_WEIGHTS)[0]],
        }
        new_form = admin.get("/asado/new").get_data(as_text=True)
        check("the new-asado form shows the photo picker when photos are configured",
              'id="foto-picker"' in new_form and "Tomar foto" in new_form and "Elegir fotos" in new_form)

        asados_before = count("SELECT COUNT(*) FROM asados")
        bad = fake_upload("grupo-a").rsplit("|", 3)
        tampered = bad[0][:-4] + "beef|" + "|".join(bad[1:])  # signature no longer matches
        admin.post("/asado/new", data={**base_form, "nombre": "Fotos Trucho", "foto": [tampered],
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        check("an asado whose photo signature doesn't verify is NOT created",
              count("SELECT COUNT(*) FROM asados") == asados_before)
        admin.post("/asado/new", data={**base_form, "nombre": "Fotos Ajenas", "foto": [fake_upload("grupo-b")],
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        check("a photo from ANOTHER group's folder is refused (and no asado created)",
              count("SELECT COUNT(*) FROM asados") == asados_before)

        two = [fake_upload("grupo-a"), fake_upload("grupo-a")]
        admin.post("/asado/new", data={**base_form, "nombre": "Asado Con Fotos", "foto": two,
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        asado_id = count("SELECT id FROM asados WHERE nombre = 'Asado Con Fotos'")
        check("an asado created with 2 verified photos stores exactly 2 photo rows",
              asado_id and count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 2)
        first_public_id = two[0].split("|")[0]
        home = admin.get("/").get_data(as_text=True)
        check("the home card shows the Portada (first photo) and the count",
              "asado-card-photo" in home and first_public_id in home and 'loading="lazy"' in home)
        page = admin.get(f"/asado/{asado_id}").get_data(as_text=True)
        check("the asado page shows a Galería with both photos",
              page.count('class="galeria-tile"') == 2 and 'id="foto-viewer"' in page)

        # --- an edit never touches photos (the REPLACED_ON_EDIT split) ---
        admin.post(f"/asado/{asado_id}/edit", data={**base_form, "nombre": "Asado Con Fotos (editado)",
                                                    "csrf_token": csrf(admin)})
        check("editing the asado keeps its photos (not wholesale-replaced)",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 2)
        check("asado_fotos is a child table but NOT one the edit replaces",
              "asado_fotos" in ar.CHILD_TABLES and "asado_fotos" not in ar.REPLACED_ON_EDIT)

        # --- adding photos later, from the asado's page (any member) ---
        resp = normal.post(f"/asado/{asado_id}/fotos",
                           data={"foto": [fake_upload("grupo-a") for _ in range(3)], "csrf_token": csrf(normal)})
        check("a normal member can add 3 photos to an asado they didn't create",
              resp.status_code == 302 and count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 5)
        log = count("SELECT COUNT(*) FROM activity_log_changes WHERE field_label = 'Fotos' AND old_value = '2' AND new_value = '5'")
        check("the activity log records it as 'Fotos: 2 -> 5'", log == 1)
        check("Actividad words it as 'añadió 3 fotos'", "añadió 3 fotos" in admin.get("/actividad").get_data(as_text=True))

        too_many = [fake_upload("grupo-a") for _ in range(fotos.MAX_FOTOS_POR_ASADO - 5 + 1)]
        normal.post(f"/asado/{asado_id}/fotos", data={"foto": too_many, "csrf_token": csrf(normal)})
        check(f"going over {fotos.MAX_FOTOS_POR_ASADO} photos is refused, writing nothing",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 5)

        # --- deleting a photo: the uploader or an admin, nobody else ---
        admins_photo = count("SELECT id FROM asado_fotos WHERE asado_id = ? AND added_by = ? ORDER BY id", asado_id, ids["admin_a"])
        normals_photo = count("SELECT id FROM asado_fotos WHERE asado_id = ? AND added_by = ? ORDER BY id", asado_id, ids["normal_a"])
        resp = normal.post(f"/asado/{asado_id}/fotos/{admins_photo}/delete", data={"csrf_token": csrf(normal)})
        check("a member can't delete a photo someone else added (403)",
              resp.status_code == 403 and count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", admins_photo) == 1)
        calls.clear()
        normal.post(f"/asado/{asado_id}/fotos/{normals_photo}/delete", data={"csrf_token": csrf(normal)})
        check("the uploader can delete their own photo",
              count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", normals_photo) == 0)
        check("...and its file is deleted on Cloudinary (fake) after the commit",
              any("/image/destroy" in url for url in calls))
        admin.post(f"/asado/{asado_id}/fotos/{admins_photo}/delete", data={"csrf_token": csrf(admin)})
        check("an admin can delete a photo", count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", admins_photo) == 0)
        check("Actividad words a removal as 'eliminó una foto'",
              "eliminó una foto" in admin.get("/actividad").get_data(as_text=True))
        check("a photo id from another asado is a 404, not someone else's photo",
              admin.post(f"/asado/{asado_id + 999}/fotos/{normals_photo}/delete",
                         data={"csrf_token": csrf(admin)}).status_code == 404)

        # --- deleting the asado: rows go, files are deleted, and a
        # Cloudinary outage can't block it ---
        remaining = count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id)

        def failing_http(request, timeout=15):
            calls.append(request.full_url)
            raise urllib.error.URLError("simulated outage")
        fotos._http = failing_http
        calls.clear()
        resp = admin.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(admin)})
        check("deleting an asado works even while Cloudinary is unreachable",
              resp.status_code == 302 and count("SELECT COUNT(*) FROM asados WHERE id = ?", asado_id) == 0)
        check("...its photo rows are gone (asado_fotos is in CHILD_TABLES)",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 0)
        check(f"...and a delete was attempted for each of its {remaining} photo files",
              sum("/image/destroy" in url for url in calls) == remaining)

        # --- the module's own checks ---
        cfg = fotos.load_config()
        good = fake_upload("grupo-a").split("|")
        check("verify_upload accepts a correctly signed photo in the group's folder",
              fotos.verify_upload(cfg, "grupo-a", good[0], good[1], good[2]))
        check("verify_upload refuses a name with characters outside the whitelist",
              not fotos.verify_upload(cfg, "grupo-a", good[0] + "\"><script>", good[1], good[2]))
        check("foto_url builds a Cloudinary URL with the size in it",
              fotos.foto_url(cfg, good[0], "thumb") == f"https://res.cloudinary.com/smoke/image/upload/{fotos.SIZES['thumb']}/{good[0]}")
    finally:
        fotos._http = original_http
        fotos.CONFIG_FILE = original_config_file
        gdb.close()

    # --- switched off: no cloudinary.txt -> no controls, nothing breaks ---
    fotos.CONFIG_FILE = os.path.join(tmp, "no-such-cloudinary.txt")
    try:
        c = flask_app.test_client()
        login(c, "admin_a", "pw-a")
        check("without cloudinary.txt the new-asado form has no photo picker",
              'id="foto-picker"' not in c.get("/asado/new").get_data(as_text=True))
        check("without cloudinary.txt /fotos/firma answers 503, not a crash",
              c.post("/fotos/firma", data={"csrf_token": csrf(c)}).status_code == 503)
        check("without cloudinary.txt the home page still renders", c.get("/").status_code == 200)
    finally:
        fotos.CONFIG_FILE = original_config_file


# ---------------------------------------------------------------------
# 17. Brasa Wrapped (issue #39)
# ---------------------------------------------------------------------
# Numbered 17: 15 is the Calculadora and 16 the Backoffice, both merged
# before this. (The Perfil PR, #38, will need its own next number.)
#
# Its own group ("grupo-w") with made-up members and a made-up year
# (2025), so every expected number below can be worked out by hand.
# "Today" is FIXED in code with wrapped_today() - never the real date.
WRAPPED_FIXTURE = {}

# The display name used to plant markup: if it ever runs, the browser
# sets window.__xss (checked in the --browser part).
WRAPPED_XSS_NAME = '<img src=x onerror="window.__xss=1">Equis'


def build_wrapped_group(tmp):
    """grupo-w: Admin W, Tito, Don Pato, a member with markup in their
    name, and one who never came to anything. Four confirmed asados in
    2025, one saved place, one unsaved address, one photo."""
    config = settings_as_config()   # the weights live in accounts.db since 3.3.0
    from brasa.commands import groups as manage_groups
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing, create_member_account, find_group_by_slug, group_db_path
    from werkzeug.security import generate_password_hash

    with contextlib.redirect_stdout(io.StringIO()):
        manage_groups.create("grupo-w", "Grupo W", "admin_w", "pw-w", "Admin W")
    accounts_db = connect_existing("accounts.db")
    group = find_group_by_slug(accounts_db, "grupo-w")
    db = connect_existing(group_db_path("grupo-w"))
    members = {"W": db.execute("SELECT id FROM users WHERE username = 'admin_w'").fetchone()["id"]}
    for key, username, name in (("T", "tito_w", "Tito"), ("P", "pato_w", "Don Pato"),
                                ("X", "xss_w", WRAPPED_XSS_NAME), ("L", "lejos_w", "Sin Asados")):
        _, members[key] = create_member_account(accounts_db, db, group["id"], username,
                                                 generate_password_hash("pw-w"), name, "normal")
    accounts_db.close()

    beef = config.CATEGORIAS_CON_DESPIECE[0]
    cut_a, cut_b = sorted(config.CORTES_VACUNO)[:2]
    coccion, superficie, local = (list(config.COCCION_WEIGHTS)[0], list(config.SUPERFICIE_WEIGHTS)[0],
                                  list(config.LOCAL_WEIGHTS)[0])
    saved_address = "Avenida Inventada 100, Ciudad Ficticia"
    unsaved_address = "Calle Secreta 742, Pueblo Imaginario"
    db.execute("INSERT INTO locations (name, address, latitude, longitude, created_by, created_at) "
               "VALUES (?, ?, -33.0, -70.0, ?, '2025-01-01 10:00:00')",
               ("Quincho Inventado", saved_address, members["W"]))
    db.commit()
    actor = ar.Actor(user_id=members["W"], name="Admin W")

    def mk(day, nombre, people, kg, location, cortes, participants):
        return ar.create(db, ar.AsadoInput(
            date=day, nombre=nombre, tipos_carne=[beef], coccion=coccion, superficie=superficie, local=local,
            location=location, people=people, total_weight=kg, cortes=cortes,
            participants=[(members[k], rol) for k, rol in participants]), actor, config.puntos)

    # Three Saturdays in a row in March (a 3-week streak, March the top
    # month), then one in July. #3 is the biggest, at an UNSAVED address.
    a1 = mk("2025-03-01", "Primer Fuego", 10, 5, saved_address, [cut_a], [("W", "Asador"), ("T", "Comensal")])
    mk("2025-03-08", "Segundo Fuego", 8, 4, saved_address, [cut_a, cut_b], [("P", "Asador"), ("W", "Comensal")])
    mk("2025-03-15", "El Gran Asado", 20, 9, unsaved_address, [],
       [("T", "Asador"), ("P", "Comensal"), ("X", "Comensal")])
    mk("2025-07-05", "Invierno", 6, 3, "", [], [("W", "Asador"), ("T", "Co-parrillero")])
    db.execute("INSERT INTO asado_fotos (asado_id, public_id, added_by, added_at) VALUES (?, ?, ?, ?)",
               (a1, "brasa/dev/grupo-w/foto1", members["T"], "2025-03-02 12:00:00"))
    db.commit()
    db.close()
    WRAPPED_FIXTURE.update(members=members, cut_a=cut_a, cut_b=cut_b,
                           saved_address=saved_address, unsaved_address=unsaved_address)


def run_wrapped(app_module, tmp, ids):
    import datetime as dt
    import json as _json
    import flask
    from brasa import wrapped
    from brasa.accounts import connect_existing, group_db_path

    section("17. Brasa Wrapped (issue #39)")
    D = dt.date

    # --- the window: 30 days, opening 7 days before the period ends ---
    def kind(d):
        w = wrapped.current_window(d)
        return None if w is None else (w.kind, w.year)
    for day, expected in ((D(2026, 6, 22), None), (D(2026, 6, 23), ("semestral", 2026)),
                          (D(2026, 7, 22), ("semestral", 2026)), (D(2026, 7, 23), None),
                          (D(2026, 12, 23), None), (D(2026, 12, 24), ("anual", 2026)),
                          (D(2027, 1, 22), ("anual", 2026)), (D(2027, 1, 23), None)):
        check(f"window on {day}: {expected or 'closed'}", kind(day) == expected, str(kind(day)))
    w28 = wrapped.current_window(D(2028, 12, 24))
    check("windows are calculated, not hard-coded (2028, a leap year: 24 Dec - 22 Jan)",
          w28 and (w28.opens, w28.closes) == (D(2028, 12, 24), D(2029, 1, 22)))
    check("next_opening(16 Dec) is 24 Dec", wrapped.next_opening(D(2026, 12, 16)) == D(2026, 12, 24))
    check("next_opening(23 Jan) is 23 Jun", wrapped.next_opening(D(2027, 1, 23)) == D(2027, 6, 23))
    w = wrapped.current_window(D(2026, 12, 26))
    check("in the first 7 days the range is '1 ene – hoy'; after, the whole period",
          wrapped.range_text(w, D(2026, 12, 26)) == "1 ene 2026 – hoy"
          and wrapped.range_text(w, D(2027, 1, 5)) == "1 ene – 31 dic 2026"
          and w.range_end(D(2026, 12, 26)) == D(2026, 12, 26) and w.range_end(D(2027, 1, 5)) == D(2026, 12, 31))

    # --- WRAPPED_HOY: a PC-only preview switch ---
    real = wrapped.asado_record.today()
    check("WRAPPED_HOY simulates the date on a PC, and says it's simulated",
          wrapped.effective_today({"WRAPPED_HOY": "2026-12-28"}) == (D(2026, 12, 28), True))
    check("WRAPPED_HOY is IGNORED on PythonAnywhere",
          wrapped.effective_today({"WRAPPED_HOY": "2026-12-28", "PYTHONANYWHERE_DOMAIN": "x"}) == (real, False))
    check("a WRAPPED_HOY that isn't a date is ignored", wrapped.effective_today({"WRAPPED_HOY": "mañana"}) == (real, False))
    check("without WRAPPED_HOY, today is the group's (Chile) date", wrapped.effective_today({}) == (real, False))

    # --- small rules ---
    fake = [{"user_id": 1, "name": "Beto", "points": 5}, {"user_id": 2, "name": "Ana", "points": 5},
            {"user_id": 3, "name": "Caro", "points": 2}]
    r = wrapped.ranking(fake)
    check("a tie for first: both rank 1, listed by name, the next is 3rd",
          [(e["name"], e["rank"]) for e in r] == [("Ana", 1), ("Beto", 1), ("Caro", 3)])
    pod = wrapped.card_podio(r)
    check("the podium card names EVERY leader on a tie ('Ana y Beto') and both get the 1st medal",
          pod["leader_names"] == "Ana y Beto" and pod["tied"] and [e["medal"] for e in pod["podium"]] == [1, 1, 3])
    check("a long tie is named up to 3, then 'y N más' (never a ten-line title)",
          wrapped.join_names("ABCDEFGHIJ") == "A, B, C y 7 más" and wrapped.join_names("AB") == "A y B")
    # Yunta by MEMBER ID: two different members both called "Tito" were at
    # one asado each with W, Ana at two. Counted by name, the two Titos
    # would pool into "Tito: 2" and tie with Ana; by id, Ana wins alone.
    def part(asado_id, uid, name):
        return {"asado_id": asado_id, "user_id": uid, "rol": "Comensal", "points": 1.0, "name": name}
    same_name = wrapped.Period(
        asados=[{"id": i, "date": D(2025, 3, i), "nombre": f"A{i}", "people": 2,
                 "total_weight": 1.0, "location": None} for i in (1, 2, 3, 4)],
        participations=[part(1, 1, "W"), part(1, 2, "Tito"),
                        part(2, 1, "W"), part(2, 3, "Tito"),
                        part(3, 1, "W"), part(3, 4, "Ana"),
                        part(4, 1, "W"), part(4, 4, "Ana")],
        cortes={}, tipos={}, fotos=[], place_names={})
    tu = wrapped.card_tu_ano(None, same_name, wrapped.ranking(same_name.participations), 1, "W")
    check("yunta is counted by member id: two members named 'Tito' don't pool (Ana, 2 asados)",
          tu["yunta"] == "Ana" and tu["together"] == 2, f"got {tu['yunta']!r}, {tu['together']}")
    check("week streak: Saturday + next Sunday are ONE week; a gap breaks the run",
          wrapped.longest_week_streak([D(2025, 3, 1), D(2025, 3, 2), D(2025, 3, 8), D(2025, 3, 22)])[0] == 2)

    # --- the deck, on grupo-w with today fixed at 28 Dec 2025 ---
    build_wrapped_group(tmp)
    m = WRAPPED_FIXTURE["members"]
    db = connect_existing(group_db_path("grupo-w"))
    today = D(2025, 12, 28)
    win = wrapped.current_window(today)

    def deck(member="W"):
        name = db.execute("SELECT name FROM users WHERE id = ?", (m[member],)).fetchone()["name"]
        return wrapped.build(db, win, today, m[member], name, "grupo-w", "Grupo W")

    dw = deck()
    ids_w = [c["id"] for c in dw["cards"]]
    check("the full deck, in order", ids_w == ["portada", "numeros", "podio", "corte", "mes", "racha", "lugar",
                                              "transicion", "tu_ano", "boleta"], str(ids_w))
    cards = {c["id"]: c["data"] for c in dw["cards"]}
    n = cards["numeros"]
    check("numbers: 4 asados, 21 kg, 44 platos, one photo",
          (n["count"], n["kg"], n["platos"], n["fotos"]) == (4, 21, 44, 1), str(n))
    check("'un asado cada X días' = days so far / asados, one decimal (362/4 = 90,5)", n["every_days"] == 90.5)
    check("corte del año: the cut in the most asados", cards["corte"]["names"] == WRAPPED_FIXTURE["cut_a"]
          and cards["corte"]["kind"] == "corte" and cards["corte"]["count"] == 2)
    check("mes: March, 3 asados, 12 bars for the year", cards["mes"]["names"] == "Marzo"
          and cards["mes"]["count"] == 3 and len(cards["mes"]["bars"]) == 12)
    check("racha: 3 weeks in a row; record = the most people (El Gran Asado, 20)",
          cards["racha"]["weeks"] == 3 and cards["racha"]["record"]["nombre"] == "El Gran Asado"
          and cards["racha"]["record"]["people"] == 20)
    check("lugar: only the SAVED place, by its name", cards["lugar"]["list"] == [{"name": "Quincho Inventado", "count": 2}])

    # Ranking = Resumen for the same period (captured from the template).
    captured = []
    flask.template_rendered.connect(lambda sender, template, context, **kw: captured.append(context)
                                    if template.name == "resumen.html" else None, weak=False)
    client = app_module.app.test_client()
    login(client, "admin_w", "pw-w")
    client.get("/resumen?year=2025")
    resumen_points = {row["name"]: round(row["total_points"], 2) for row in captured[-1]["rows"]}
    period = wrapped.load_period(db, win.start, win.range_end(today))
    wrapped_points = {e["name"]: e["points"] for e in wrapped.ranking(period.participations)}
    check("the Wrapped's ranking has the same points as Resumen filtered to 2025", resumen_points == wrapped_points,
          f"{resumen_points} vs {wrapped_points}")
    client.get("/resumen?year=2025&semester=1")
    sem = wrapped.load_period(db, D(2025, 1, 1), D(2025, 6, 30))
    check("...and as Resumen filtered to the 1st semester",
          {r["name"]: round(r["total_points"], 2) for r in captured[-1]["rows"]}
          == {e["name"]: e["points"] for e in wrapped.ranking(sem.participations)})

    # A PLANNED asado in the period changes nothing.
    before = _json.dumps(dw, sort_keys=True, default=str)
    from brasa import asado_record as ar
    config = settings_as_config()
    planned = ar.create(db, ar.AsadoInput(
        date="2025-12-20", nombre="Plan Gigante", tipos_carne=[config.CATEGORIAS_CON_DESPIECE[0]],
        coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
        local=list(config.LOCAL_WEIGHTS)[0], people=500, total_weight=300,
        location=WRAPPED_FIXTURE["saved_address"], participants=[(m["L"], "Asador")]),
        ar.Actor(user_id=m["W"], name="Admin W"), config.puntos)
    db.execute("UPDATE asados SET status = ? WHERE id = ?", (ar.PLANIFICADO, planned))
    db.commit()
    check("a PLANNED asado in the period doesn't change a single number", _json.dumps(deck(), sort_keys=True, default=str) == before)
    check("...and its only participant still gets the 'no te tocó' card",
          [c["id"] for c in deck("L")["cards"]][-1] == "sin_parrilla" and deck("L")["boleta"] is None)

    # The personal cards.
    tu = {c["id"]: c["data"] for c in deck("T")["cards"]}["tu_ano"]
    check("Tito's place counts only his asados at SAVED places (1 at Quincho Inventado)",
          (tu["place"], tu["place_count"]) == ("Quincho Inventado", 1), str((tu["place"], tu["place_count"])))
    check("Tito's yunta is Admin W (2 asados together)", (tu["yunta"], tu["together"]) == ("Admin W", 2))
    xs = {c["id"]: c["data"] for c in deck("X")["cards"]}["tu_ano"]
    check("a member whose asados were all at unsaved places gets no 'Tu lugar' row", xs["place"] is None)
    pato = {c["id"]: c["data"] for c in deck("P")["cards"]}["tu_ano"]
    leader = wrapped.ranking(period.participations)[0]
    check("not first: the sentence names the leader and the gap",
          pato["rank"] > 1 and pato["leaders"] == leader["name"] and pato["gap"])
    bol = dw["boleta"]
    check("the Boleta: 3 asados, 2 as asador, 12,0 kg, a stable 'YYYY-NNNN' code",
          bol["rows"][0][1] == "3" and bol["rows"][1][1] == "2" and bol["rows"][2][1] == "12,0"
          and re.fullmatch(r"2025-\d{4}", bol["code"]) and bol["code"] == deck()["boleta"]["code"], str(bol))
    check("the downloaded image's name", bol["filename"] == "brasa-wrapped-2025.png")

    # --- over HTTP ---
    anon = app_module.app.test_client()
    check("/wrapped needs a login", is_login_redirect(anon.get("/wrapped")))
    with wrapped_today("2025-11-01"):
        r = client.get("/wrapped")
        home = client.get(r.headers.get("Location", "/")).get_data(as_text=True)
    check("outside the window /wrapped sends you home (302), never an error",
          r.status_code == 302 and urlparse(r.headers["Location"]).path == "/")
    check("...with 'El Wrapped vuelve el 24 de diciembre'", "El Wrapped vuelve el 24 de diciembre" in home)
    check("...and no banner on the home page outside the window", "wrapped-banner" not in home)

    with wrapped_today("2025-12-28"):
        html = client.get("/wrapped").get_data(as_text=True)
        home = client.get("/").get_data(as_text=True)
        s5 = client.get("/wrapped?s=5&quieto=1").get_data(as_text=True)
        s_bad = client.get("/wrapped?s=abc").get_data(as_text=True)
        s_big = client.get("/wrapped?s=999").get_data(as_text=True)
    check("/wrapped renders 10 cards and says '1 de 10'",
          html.count('class="wrapped-card ') == 10 and "1 de 10" in html)
    version = app_module.VERSION
    check("/wrapped loads static/wrapped.css with the same ?v= cache busting as style.css",
          f"/static/wrapped.css?v={version}" in html and f"/static/style.css?v={version}" in html)
    check("...and no other page does (the home page doesn't download it)", "wrapped.css" not in home)
    check("...and it's served", client.get("/static/wrapped.css").status_code == 200)
    all_css = "".join(f.read_text(encoding="utf-8") for f in (REPO_ROOT / "static").glob("*.css"))
    check("the Wrapped uses BRAND.md's type scale (no --text-display tokens of its own)",
          "--text-display" not in all_css)
    check("the home banner shows inside the window, with the count and the closing date",
          "wrapped-banner" in home and "4 asados, un podio" in home and "22 de enero" in home)
    check("?s=5 starts on card 5 and ?quieto=1 turns animation off",
          'data-start="5"' in s5 and 'data-still="1"' in s5)
    check("?s= that isn't a number starts at 1; too big is clamped to the last card",
          'data-start="1"' in s_bad and 'data-start="10"' in s_big)
    for address in (WRAPPED_FIXTURE["saved_address"], WRAPPED_FIXTURE["unsaved_address"]):
        check(f"no address on the Wrapped page ({address[:16]}...)", address not in html)
    check("the place appears by its saved NAME", "Quincho Inventado" in html)
    check("the Boleta's data is on the page as JSON (|tojson), for the canvas",
          'id="wrapped-boleta-data"' in html and bol["code"] in html)

    # A card with no data disappears, and the counter adjusts by itself.
    db.execute("UPDATE locations SET address = 'Otra Calle 1'")
    db.commit()
    with wrapped_today("2025-12-28"):
        html9 = client.get("/wrapped").get_data(as_text=True)
    check("no saved place used -> no 'Lugar' card, and the deck says '1 de 9'",
          'data-card="lugar"' not in html9 and html9.count('class="wrapped-card ') == 9 and "1 de 9" in html9
          and html9.count('class="wrapped-seg"') == 9)
    db.execute("UPDATE locations SET address = ?", (WRAPPED_FIXTURE["saved_address"],))
    db.commit()

    # Markup in a display name is printed as text.
    xc = app_module.app.test_client()
    login(xc, "xss_w", "pw-w")
    with wrapped_today("2025-12-28"):
        xhtml = xc.get("/wrapped").get_data(as_text=True)
    check("a display name with markup is escaped on /wrapped (never raw HTML)",
          WRAPPED_XSS_NAME not in xhtml and "&lt;img" in xhtml)

    # Too few asados: the semester window of 2026 has none.
    with wrapped_today("2026-06-25"):
        few = client.get("/wrapped").get_data(as_text=True)
        home_few = client.get("/").get_data(as_text=True)
    check("fewer than 3 asados: one 'Todavía faltan asados' card",
          "Todavía faltan asados" in few and few.count('class="wrapped-card ') == 1 and "1 de 1" in few)
    check("...and no banner on the home page", "wrapped-banner" not in home_few)
    db.close()


def run_wrapped_browser(app_module, tmp):
    """The parts only a real browser can check: "reduce motion" shows the
    final state at once, the Boleta really becomes a 1080x1920 PNG, card
    2 and 9 fit at 320 and 375px, and a display name
    with markup never runs as script. Screenshots of every card at 375px
    and 1280px go into the screenshots folder, for a human look."""
    section("17b. Brasa Wrapped in a browser")
    if not WRAPPED_FIXTURE:
        note("skipped: section 17 didn't build grupo-w")
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        note("playwright not installed")
        return
    from werkzeug.serving import make_server

    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    shots = Path(tempfile.mkdtemp(prefix="asados-smoke-wrapped-"))

    def login_page(page, username):
        page.goto(base + "/login")
        page.fill('input[name="username"]', username)
        page.fill('input[name="password"]', "pw-w")
        page.click('button[type="submit"], input[type="submit"]')
        page.wait_for_load_state("networkidle")

    try:
        with wrapped_today("2025-12-28"), sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                note("chromium not installed for Playwright", str(e).splitlines()[0])
                return

            # 1. "Reduce motion": final values the moment the card shows.
            ctx = browser.new_context(reduced_motion="reduce", viewport={"width": 375, "height": 740})
            page = ctx.new_page()
            login_page(page, "admin_w")
            page.goto(base + "/wrapped?s=2")
            nums = page.evaluate("[...document.querySelectorAll('.wrapped-card.is-active [data-count-to]')]"
                                 ".map(e => e.textContent.trim())")
            opacity = page.evaluate("Math.min(...[...document.querySelectorAll('.wrapped-card.is-active [data-at]')]"
                                    ".map(e => +getComputedStyle(e).opacity))")
            check("reduce motion: card 2's numbers are final at once (4, 21, 44)", nums == ["4", "21", "44"], str(nums))
            check("reduce motion: nothing is half-faded at load", opacity == 1, str(opacity))

            # 2. The Boleta as a PNG, 1080x1920.
            page.goto(base + "/wrapped?s=10&quieto=1", wait_until="networkidle")
            size = page.evaluate("brasaWrapped.boletaPng().then(b => createImageBitmap(b)).then(i => [i.width, i.height])")
            check("the Boleta becomes a 1080x1920 PNG", size == [1080, 1920], str(size))
            png = page.evaluate("brasaWrapped.boletaPng().then(b => b.type)")
            check("...of type image/png", png == "image/png", str(png))
            # Saved next to the screenshots, to look at with your own eyes.
            import base64
            data_url = page.evaluate("brasaWrapped.boletaPng().then(b => new Promise(ok => {"
                                     " const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(b); }))")
            (shots / "wrapped-boleta.png").write_bytes(base64.b64decode(data_url.split(",", 1)[1]))

            # 3. Navigation: a tap on the right advances, on the left goes back.
            page.goto(base + "/wrapped?s=1&quieto=1", wait_until="networkidle")
            page.mouse.click(300, 400)
            after_next = page.inner_text("#wrapped-counter")
            page.mouse.click(40, 400)
            after_prev = page.inner_text("#wrapped-counter")
            page.keyboard.press("ArrowRight")
            after_key = page.inner_text("#wrapped-counter")
            check("tap right = next, tap left = back, arrow key = next",
                  (after_next, after_prev, after_key) == ("2 de 10", "1 de 10", "2 de 10"),
                  str((after_next, after_prev, after_key)))
            ctx.close()

            # 4. Cards 2 (the big numbers) and 9 (your year) at 320 and
            #    375px, the two sizes the big --text-3xl figures have to
            #    fit: nothing sticks out sideways or below the card, and a
            #    screenshot of each for a human look.
            for width, height in ((320, 640), (375, 740)):
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                login_page(page, "admin_w")
                for i in (2, 9):
                    page.goto(base + f"/wrapped?s={i}&quieto=1", wait_until="networkidle")
                    side, below = page.evaluate("""() => {
                        const card = document.querySelector('.wrapped-card.is-active');
                        const box = card.getBoundingClientRect();
                        let side = 0, below = 0;
                        card.querySelectorAll('*').forEach(e => {
                            const r = e.getBoundingClientRect();
                            if (!r.width && !r.height) return;
                            side = Math.max(side, r.right - box.right, box.left - r.left);
                            below = Math.max(below, r.bottom - box.bottom);
                        });
                        return [Math.max(side, document.documentElement.scrollWidth - window.innerWidth), below];
                    }""")
                    check(f"{width}px: nothing on card {i} goes past the screen's edge or below the card",
                          side <= 0.5 and below <= 0.5, f"{side:.1f}px sideways, {below:.1f}px below")
                    page.screenshot(path=str(shots / f"wrapped-{width}-check-{i:02d}.png"))
                ctx.close()

            # 5. Screenshots of every card, phone and computer.
            for width, height in ((375, 740), (1280, 860)):
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                login_page(page, "admin_w")
                for i in range(1, 11):
                    page.goto(base + f"/wrapped?s={i}&quieto=1", wait_until="networkidle")
                    page.screenshot(path=str(shots / f"wrapped-{width}-{i:02d}.png"))
                page.goto(base + "/", wait_until="networkidle")
                page.screenshot(path=str(shots / f"wrapped-{width}-banner.png"))
                ctx.close()

            # 6. A display name with markup never runs, on any card.
            ctx = browser.new_context(viewport={"width": 375, "height": 740})
            page = ctx.new_page()
            login_page(page, "xss_w")
            fired = False
            for i in range(1, 11):
                page.goto(base + f"/wrapped?s={i}", wait_until="networkidle")
                fired = fired or page.evaluate("window.__xss === 1")
            page.evaluate("brasaWrapped.boletaPng()")
            check("no script runs from a display name on any Wrapped card", not fired)
            ctx.close()
            browser.close()
    finally:
        server.shutdown()
    print(f"  Wrapped screenshots: {shots}")
def run_calculadora(app_module, tmp, ids):
    """The Calculadora de Asado: calculadora.py's maths against worked
    examples (the source's own rules, docs/research/corralesdelsur-
    calculadora-de-asado.md), the query string that must never crash or
    echo what it's given, and the page itself. Tested at the module's
    interface first, like asado_record in section 10."""
    from brasa import calculadora as calc
    from werkzeug.datastructures import MultiDict

    section("15. calculadora de asado")

    def entrada(hombres=0, mujeres=0, ninos=0, modalidad="plato", parrilla="carbon",
                carnes=("vacuno", "cerdo", "pollo", "embutidos")):
        return calc.Entrada(hombres, mujeres, ninos, modalidad, parrilla, tuple(carnes))

    def close(a, b):
        return abs(a - b) < 1e-9

    # --- the meat total: grams per portion x portions ---
    r = calc.calcular(entrada(hombres=10))
    check("10 men, plato -> 4.5 kg of meat", close(r.carne_total_kg, 4.5), f"got {r.carne_total_kg}")
    r = calc.calcular(entrada(hombres=10, modalidad="picoteo"))
    check("10 men, picoteo -> 2.75 kg", close(r.carne_total_kg, 2.75), f"got {r.carne_total_kg}")
    r = calc.calcular(entrada(mujeres=10))
    check("a woman counts 0.7 of a portion (10 -> 3.15 kg)", close(r.carne_total_kg, 3.15), f"got {r.carne_total_kg}")
    r = calc.calcular(entrada(ninos=10))
    check("a child counts 0.5 of a portion (10 -> 2.25 kg)", close(r.carne_total_kg, 2.25), f"got {r.carne_total_kg}")

    # --- the split between the ticked meats ---
    r = calc.calcular(entrada(hombres=10))
    kg = {c["clave"]: c["kg"] for c in r.carnes}
    check("all four meats split 45/20/20/15",
          close(kg["vacuno"], 2.025) and close(kg["cerdo"], 0.9) and close(kg["pollo"], 0.9) and close(kg["embutidos"], 0.675),
          f"got {kg}")
    r = calc.calcular(entrada(hombres=13, carnes=("vacuno", "cerdo")))
    kg = {c["clave"]: c["kg"] for c in r.carnes}
    check("only vacuno + cerdo: shares are 45/65 and 20/65",
          close(kg["vacuno"], 5.85 * 45 / 65) and close(kg["cerdo"], 5.85 * 20 / 65), f"got {kg}")
    check("the shares always add up to the total",
          close(sum(c["kg"] for c in r.carnes), r.carne_total_kg))

    # --- the extras ---
    r = calc.calcular(entrada(hombres=4, mujeres=4))   # the page's defaults: 6.8 portions, 3.06 kg
    check("defaults: charcoal is meat kg rounded UP to 0.5 (3.06 -> 3.5)", r.carbon_kg == 3.5, f"got {r.carbon_kg}")
    check("defaults: 8 bread, 4 L drinks, 6 L beer/wine, 2 salads, 46 g salt",
          (r.pan_unidades, r.bebida_litros, r.alcohol_litros, r.ensaladas, r.sal_gramos) == (8, 4.0, 6.0, 2, 46),
          f"got {(r.pan_unidades, r.bebida_litros, r.alcohol_litros, r.ensaladas, r.sal_gramos)}")
    r = calc.calcular(entrada(hombres=2))
    check("charcoal never below the 3 kg minimum (0.9 kg of meat -> 3)", r.carbon_kg == 3.0, f"got {r.carbon_kg}")
    r = calc.calcular(entrada(hombres=2, parrilla="gas"))
    check("a gas grill needs no charcoal", r.carbon_kg is None)
    r = calc.calcular(entrada(hombres=3, ninos=2, modalidad="picoteo"))
    check("picoteo: 2 bread per adult + 1 per child (3 adults, 2 kids -> 8)", r.pan_unidades == 8, f"got {r.pan_unidades}")
    r = calc.calcular(entrada(ninos=3))
    check("children only: no beer/wine, still drinks and a salad",
          r.alcohol_litros == 0 and r.bebida_litros == 1.5 and r.ensaladas == 1,
          f"got {(r.alcohol_litros, r.bebida_litros, r.ensaladas)}")
    check("nobody coming -> no result", calc.calcular(entrada()) is None)
    # 0.1 * 3 is 0.30000000000000004 in floating point; a bare ceil()
    # would turn that into 0.4. The guard inside _redondear_arriba
    # must keep it at 0.3.
    check("rounding up is float-safe (0.1 x 3 rounded up to 0.1 stays 0.3)",
          close(calc._redondear_arriba(0.1 * 3, 0.1), 0.3), f"got {calc._redondear_arriba(0.1 * 3, 0.1)}")

    # --- the parameters really are the one place that decides ---
    saved = dict(calc.GRAMOS_POR_PORCION)
    try:
        calc.GRAMOS_POR_PORCION["plato"] = 500
        r = calc.calcular(entrada(hombres=10))
        check("changing GRAMOS_POR_PORCION changes the result (500 g -> 5 kg)", close(r.carne_total_kg, 5.0),
              f"got {r.carne_total_kg}")
    finally:
        calc.GRAMOS_POR_PORCION.clear()
        calc.GRAMOS_POR_PORCION.update(saved)
    check("every meat in CARNES has a share in REPARTO_CARNES, and vice versa",
          set(calc.CARNES) == set(calc.REPARTO_CARNES))

    # --- formatting (Chilean decimal comma) ---
    for kg, want in ((0.43, "430 g"), (0.996, "1 kg"), (3.24, "3,2 kg"), (4.0, "4 kg"), (0, "0 kg")):
        check(f"fmt_kg({kg}) -> {want!r}", calc.fmt_kg(kg) == want, f"got {calc.fmt_kg(kg)!r}")

    # --- reading the query string: never raises, never echoes ---
    e = calc.leer_entrada(MultiDict())
    check("no query string -> the defaults (4 men, 4 women, vacuno+cerdo+embutidos)",
          (e.hombres, e.mujeres, e.ninos, e.carnes) == (4, 4, 0, ("vacuno", "cerdo", "embutidos")))
    e = calc.leer_entrada(MultiDict([("calcular", "1"), ("hombres", "2")]))
    check("submitted with no meat ticked -> vacuno alone", e.carnes == ("vacuno",), f"got {e.carnes}")
    e = calc.leer_entrada(MultiDict([("calcular", "1"), ("hombres", "abc"), ("mujeres", "-3"), ("ninos", "500"),
                                     ("modalidad", "brunch"), ("parrilla", "lena"),
                                     ("carne", "embutidos"), ("carne", "<b>x</b>"), ("carne", "vacuno")]))
    check("bad counts: 'abc' -> default, -3 -> 0, 500 -> the maximum",
          (e.hombres, e.mujeres, e.ninos) == (4, 0, calc.MAX_PERSONAS), f"got {(e.hombres, e.mujeres, e.ninos)}")
    check("unknown modalidad/parrilla fall back to the defaults", (e.modalidad, e.parrilla) == ("plato", "carbon"))
    check("unknown meats are dropped, known ones kept in the page's order", e.carnes == ("vacuno", "embutidos"),
          f"got {e.carnes}")

    # --- the page ---
    c = app_module.app.test_client()
    login(c, "admin_a", "pw-a")
    html = c.get("/calculadora").get_data(as_text=True)
    check("GET /calculadora shows the defaults' total (3,1 kg) and charcoal (3,5 kg)",
          "Carne total" in html and "3,1 kg" in html and "3,5 kg" in html)
    resp = c.get("/calculadora?calcular=1&hombres=0&mujeres=0&ninos=0")
    check("0 people -> asks for at least one person, no total",
          resp.status_code == 200 and "Agrega al menos una persona" in resp.get_data(as_text=True)
          and "Carne total" not in resp.get_data(as_text=True))
    resp = c.get("/calculadora?calcular=1&hombres=1&parrilla=gas&carne=pollo&carne=%3Cscript%3Ealert(1)%3C/script%3E"
                 "&modalidad=%3Cimg%20src=x%3E&hombres=%22%3E%3Cb%3E")
    body = resp.get_data(as_text=True)
    check("markup in the query string -> 200 and never echoed",
          resp.status_code == 200 and "<script>alert(1)" not in body and "<img src=x" not in body and '"><b>' not in body)
    # The result's charcoal row ends "Carbón</span></span>"; the
    # Parrilla chip with the same word ends "Carbón</span></label>".
    squeeze = lambda s: re.sub(r"\s+", "", s)
    check("charcoal grill: the result has a Carbón row", "Carbón</span></span>" in squeeze(html))
    check("gas grill: the result has no Carbón row", "Carbón</span></span>" not in squeeze(body))
    # The calculator is reached through Herramientas, linked from the
    # navbar on every page.
    home = c.get("/").get_data(as_text=True)
    check("the navbar links to Herramientas", 'href="/herramientas"' in home)
    # Ubicaciones moved off the navbar (Dec 2026) into a card on Config,
    # and its page keeps Config marked as the current section.
    cfg = c.get("/config").get_data(as_text=True)
    check("Config links to Ubicaciones", 'href="/ubicaciones"' in cfg)
    ubi = c.get("/ubicaciones").get_data(as_text=True)
    check("on /ubicaciones the navbar marks Config",
          re.search(r'href="/config"\s+class="nav-link\s+nav-current', ubi) is not None)
    tools = c.get("/herramientas")
    check("/herramientas -> 200 and links to the calculator",
          tools.status_code == 200 and 'href="/calculadora"' in tools.get_data(as_text=True))
    # The navbar's own name is a link to the logged-in member's profile,
    # marked current only on THEIR profile, not on someone else's.
    m = re.search(r'<a href="(/perfil)"[^>]*class="nav-username', home)
    check("the navbar name links to your own profile", m is not None)
    if m:
        own = c.get(m.group(1)).get_data(as_text=True)
        check("on your own profile the name is marked current",
              re.search(r'class="nav-username\s+nav-current', own) is not None)
        check("on the home page the name is not marked current",
              re.search(r'class="nav-username\s+nav-current', home) is None)


def run_backoffice(app_module, tmp, ids):
    """The backoffice (Dec 2026): who gets in (staff only, 404 for
    everyone else), the two-step review/confirm save, the rules on a
    weight, retiring and adding options, that a change reaches the next
    save but never a stored point, the change log, and the migration
    that moved the weights out of config.py."""
    from brasa import config
    from brasa import ajustes
    from brasa import asado_record as ar
    from brasa.commands import groups as manage_groups
    from migrations import m006_add_backoffice as mig
    from brasa.accounts import connect_existing

    flask_app = app_module.app
    section("16. backoffice")

    # --- the weights live in ONE place now ---------------------------
    for gone in ("TIPO_CARNE_WEIGHTS", "COCCION_WEIGHTS", "SUPERFICIE_WEIGHTS", "LOCAL_WEIGHTS",
                 "ROL_WEIGHTS", "CATEGORIAS_CON_DESPIECE", "ICONOS_TIPO_CARNE", "calculate_points"):
        check(f"config.py no longer has {gone} (a second copy would be ignored)", not hasattr(config, gone))
    acc = connect_existing(app_module.ACCOUNTS_DATABASE)
    check("a fresh install starts with the moved values (manage_groups seeds categorias)",
          acc.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == len(mig.VALORES_INICIALES))
    acc.close()

    def puntos_now():
        return settings_as_config().puntos

    def cat(variable, nombre):
        return puntos_now().buscar(variable, nombre)

    # --- who gets in -------------------------------------------------
    admin = flask_app.test_client()
    login(admin, "admin_a", "pw-a")
    for method, url in (("GET", "/backoffice/"), ("GET", "/backoffice/puntos"),
                        ("GET", "/backoffice/registro"), ("POST", "/backoffice/puntos/guardar")):
        resp = admin.get(url) if method == "GET" else admin.post(url, data={"csrf_token": csrf(admin)})
        check(f"a NON-staff group admin gets 404 for {method} {url}", resp.status_code == 404, f"got {resp.status_code}")
    check("Configuración has no backoffice link for non-staff",
          "/backoffice" not in admin.get("/config").get_data(as_text=True))

    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc_on = manage_groups.set_staff("admin_a", "on")
        rc_bad = manage_groups.set_staff("nadie", "on")
        rc_word = manage_groups.set_staff("admin_a", "maybe")
        rc_dev = manage_groups.create_staff("dev", "pw-dev")
        rc_dup = manage_groups.create_staff("admin_a", "x")
    check("manage.py staff <user> on works", rc_on == 0, quiet.getvalue())
    check("... and refuses an unknown login, or a word other than on/off", rc_bad == 1 and rc_word == 1)
    check("manage.py create-staff makes a groupless staff login, refuses a taken name", rc_dev == 0 and rc_dup == 1)

    resp = admin.get("/backoffice/")
    check("staff: /backoffice/ -> Puntos", resp.status_code == 302 and resp.headers["Location"].endswith("/backoffice/puntos"))
    html = admin.get("/backoffice/puntos").get_data(as_text=True)
    check("staff: Puntos lists every option, with the formula shown read-only",
          all(c.nombre in html for c in puntos_now().categorias) and config.FORMULA in html)
    check("staff with a group: Configuración links to the backoffice",
          "/backoffice/" in admin.get("/config").get_data(as_text=True))
    check("staff with a group: the backoffice links back to the group site", 'href="/"' in html)

    dev = flask_app.test_client()
    resp = login(dev, "dev", "pw-dev")
    check("a groupless staff login lands in the backoffice", resp.status_code == 302 and "/backoffice" in resp.headers["Location"],
          f"{resp.status_code} {resp.headers.get('Location')}")
    check("... /login sends it back there instead of looping", "/backoffice" in dev.get("/login").headers.get("Location", ""))
    check("... a group page still asks it to log in (it has no group)", is_login_redirect(dev.get("/")))
    check("... and it can open Puntos", dev.get("/backoffice/puntos").status_code == 200)

    # --- an asado saved BEFORE any change, to prove it never moves -----
    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    p0 = puntos_now()
    carne0 = [c.nombre for c in p0.de("carne", False) if not c.abre_cortes]
    retirable = carne0[-1]                     # a non-beef Tipo de Carne we'll retire
    rol0 = p0.de("rol", False)[0].nombre

    def asado(nombre, tipos, coccion, fecha="2026-04-01", rol=None):
        return ar.AsadoInput(date=fecha, nombre=nombre, tipos_carne=tipos, coccion=coccion,
                             superficie=p0.de("superficie", False)[0].nombre, local=p0.de("local", False)[0].nombre,
                             participants=[(ids["admin_a"], rol or rol0)])

    old_id = ar.create(db, asado("Antes del cambio", [retirable], "Gas"), actor, p0)
    old_points = db.execute("SELECT points FROM participations WHERE asado_id = ?", (old_id,)).fetchone()[0]

    # --- the two-step save -------------------------------------------
    def editar(client, variable, pesos=None, retirar=(), reactivar=(), iconos=None, abre=None):
        """The Puntos form for one variable, as the page submits it, with
        some values changed."""
        pesos, iconos, abre = pesos or {}, iconos or {}, abre or {}
        data = {"csrf_token": csrf(client), "accion": "editar", "variable": variable, "filas": []}
        for c in puntos_now().de(variable):
            data["filas"].append(str(c.id))
            data[f"peso-{c.id}"] = pesos.get(c.nombre, ajustes.fmt_peso(c.peso))
            if (c.activa and c.nombre not in retirar) or c.nombre in reactivar:
                data[f"activa-{c.id}"] = "1"
            if variable == "carne":
                data[f"icono-{c.id}"] = iconos.get(c.nombre, c.icono)
                if abre.get(c.nombre, c.abre_cortes):
                    data[f"abre_cortes-{c.id}"] = "1"
        return data

    gas_id = cat("coccion", "Gas").id
    form = editar(admin, "coccion", pesos={"Gas": "0,9"})       # a COMMA, as people type it
    resp = admin.post("/backoffice/puntos/revisar", data=form)
    page = resp.get_data(as_text=True)
    check("Revisar shows old -> new (0,7 -> 0,9)", resp.status_code == 200 and "0,7" in page and "0,9" in page)
    check("Revisar mentions that planned asados pick it up on their next save", "planificados" in page)
    check("Revisar writes NOTHING", cat("coccion", "Gas").peso == 0.7)
    resp = admin.post("/backoffice/puntos/guardar", data={k: v for k, v in form.items() if k != "csrf_token"})
    check("Confirmar without a CSRF token -> 400", resp.status_code == 400, f"got {resp.status_code}")
    resp = admin.post("/backoffice/puntos/guardar", data=form)
    check("Confirmar saves it", resp.status_code == 302 and cat("coccion", "Gas").peso == 0.9, f"{resp.status_code}")
    acc = connect_existing(app_module.ACCOUNTS_DATABASE)
    log = acc.execute("SELECT * FROM ajustes_registro ORDER BY id DESC LIMIT 1").fetchone()
    acc.close()
    check("... and logs it: who, what, old -> new",
          log is not None and (log["actor"], log["objeto"], log["campo"], log["antes"], log["despues"])
          == ("admin_a", f"{config.VARIABLE_LABELS['coccion']} · Gas", "Peso", "0,7", "0,9"), str(dict(log) if log else None))
    check("Registro shows the change", "Cocción · Gas" in admin.get("/backoffice/registro").get_data(as_text=True))
    resp = admin.post("/backoffice/puntos/revisar", data=editar(admin, "coccion"))
    check("reviewing an unchanged table says there's nothing to save, writes nothing",
          resp.status_code == 302 and "nada" in unquote(resp.headers["Location"]))

    # --- the change reaches the next save, never a stored point --------
    s = settings_as_config()
    api = admin.get("/api/points", query_string={"tipo_carne": [retirable], "coccion": "Gas",
                                                  "superficie": p0.de("superficie", False)[0].nombre,
                                                  "local": p0.de("local", False)[0].nombre, "rol": rol0}).get_json()
    check("/api/points uses the new weight at once", api["points"] == s.calculate_points(
        [retirable], "Gas", p0.de("superficie", False)[0].nombre, p0.de("local", False)[0].nombre, rol0)
        and api["points"] != old_points, str(api))
    check("an asado saved before the change keeps its points",
          db.execute("SELECT points FROM participations WHERE asado_id = ?", (old_id,)).fetchone()[0] == old_points)
    new_id = ar.create(db, asado("Después del cambio", [retirable], "Gas"), actor, s.puntos)
    check("the next asado saved freezes the new weight",
          db.execute("SELECT coccion_weight FROM asados WHERE id = ?", (new_id,)).fetchone()[0] == 0.9)

    # --- the rules on a weight (each refused, nothing written) ---------
    for bad, why in (("11", "over 10"), ("-1", "below 0"), ("0,123", "3 decimals"), ("abc", "not a number"),
                     ("", "empty"), ("nan", "NaN"), ("1e1", "10 written oddly is fine?")):
        if bad == "1e1":
            continue  # Decimal accepts it as 10 - a legal weight; not a refusal case
        resp = admin.post("/backoffice/puntos/revisar", data=editar(admin, "coccion", pesos={"Gas": bad}))
        check(f"a weight of {bad!r} is refused ({why})",
              resp.status_code == 302 and "error=" in resp.headers["Location"] and cat("coccion", "Gas").peso == 0.9)
    check("parse_peso accepts 0, 10, 0.25 and 0,25",
          [ajustes.parse_peso(x) for x in ("0", "10", "0.25", "0,25")] == [0, 10, 0.25, 0.25])
    locales = [c.nombre for c in puntos_now().de("local")]
    resp = admin.post("/backoffice/puntos/revisar", data=editar(admin, "local", retirar=locales))
    check("retiring EVERY option of a variable is refused", "error=" in resp.headers.get("Location", ""))
    for label, tamper in (("an unknown row id", {"filas": ["99999"]}), ("an unknown variable", {"variable": "sabor"}),
                          ("an unknown action", {"accion": "borrar"})):
        resp = admin.post("/backoffice/puntos/revisar", data={**editar(admin, "coccion"), **tamper})
        check(f"a tampered form ({label}) is refused", "error=" in resp.headers.get("Location", ""))

    # --- retiring an option --------------------------------------------
    form = editar(admin, "carne", retirar=[retirable])
    admin.post("/backoffice/puntos/guardar", data=form)
    check(f"retiring {retirable!r} works", not cat("carne", retirable).activa)
    s = settings_as_config()
    new_form = admin.get("/asado/new").get_data(as_text=True)
    check("a retired option is gone from the new-asado form", f'value="{retirable}"' not in new_form)
    try:
        ar.create(db, asado("Con retirada", [retirable], "Gas"), actor, s.puntos)
        check("a NEW asado can't use a retired option (even a tampered form)", False, "was accepted")
    except ar.AsadoInvalid:
        check("a NEW asado can't use a retired option (even a tampered form)", True)
    view = admin.get(f"/asado/{old_id}").get_data(as_text=True)
    check("an old asado that has it still offers it in its edit form, marked (retirado)",
          f'value="{retirable}"' in view and "(retirado)" in view)
    try:
        ar.update(db, old_id, asado("Antes del cambio, editado", [retirable], "Gas"), actor, s.puntos)
        kept = db.execute("SELECT tipo_carne FROM asado_tipo_carne WHERE asado_id = ?", (old_id,)).fetchone()[0]
        check("... and saves with it kept", kept == retirable, kept)
    except ar.AsadoInvalid as e:
        check("... and saves with it kept", False, str(e))
    try:
        ar.update(db, new_id, asado("Otro", [retirable, carne0[0]], "Gas"), actor, s.puntos)
        check("an edit may keep a retired option it had, next to an active one", True)
    except ar.AsadoInvalid as e:
        check("an edit may keep a retired option it had, next to an active one", False, str(e))
    other = ar.create(db, asado("Sin la retirada", [carne0[0]], "Gas"), actor, s.puntos)
    try:
        ar.update(db, other, asado("Sin la retirada", [retirable], "Gas"), actor, s.puntos)
        check("an edit can't ADD a retired option the asado didn't have (really)", False, "was accepted")
    except ar.AsadoInvalid:
        check("an edit can't ADD a retired option the asado didn't have (really)", True)
    resp = admin.post("/backoffice/puntos/revisar",
                      data={"csrf_token": csrf(admin), "accion": "nueva", "variable": "carne",
                            "nombre": retirable.upper(), "peso": "1"})
    check("adding a name that exists but is retired says to reactivate it",
          "retirada" in unquote(resp.headers.get("Location", "")))
    admin.post("/backoffice/puntos/guardar", data=editar(admin, "carne", reactivar=[retirable]))
    check("reactivating it brings it back", cat("carne", retirable).activa)

    # --- adding an option ------------------------------------------------
    nueva = {"csrf_token": csrf(admin), "accion": "nueva", "variable": "carne",
             "nombre": "  Jabalí   de campo ", "peso": "0,85", "icono": "🐗"}
    resp = admin.post("/backoffice/puntos/revisar", data=nueva)
    check("Revisar shows a new option", resp.status_code == 200 and "Jabalí de campo" in resp.get_data(as_text=True))
    admin.post("/backoffice/puntos/guardar", data=nueva)
    j = cat("carne", "Jabalí de campo")
    check("adding saves it (spaces tidied), active, last in order, with its icon",
          j is not None and j.activa and j.peso == 0.85 and j.icono == "🐗"
          and j.orden == max(c.orden for c in puntos_now().de("carne")))
    check("... it appears in the new-asado form at once", 'value="Jabalí de campo"' in admin.get("/asado/new").get_data(as_text=True))
    resp = admin.post("/backoffice/puntos/revisar", data={**nueva, "nombre": "jabalí DE campo"})
    check("a duplicate name (any case) is refused", "error=" in resp.headers.get("Location", ""))
    resp = admin.post("/backoffice/puntos/revisar", data={**nueva, "nombre": "Ciervo", "peso": "12"})
    check("a new option with a bad weight is refused", "error=" in resp.headers.get("Location", ""))

    # --- "opens the cut picker" is a switch now --------------------------
    bifes = next(c.nombre for c in puntos_now().de("carne") if not c.abre_cortes and c.nombre != "Jabalí de campo")
    admin.post("/backoffice/puntos/guardar", data=editar(admin, "carne", abre={bifes: True}))
    s = settings_as_config()
    check(f"switching 'abre cortes' on for {bifes!r} reaches the settings", bifes in s.CATEGORIAS_CON_DESPIECE)
    corte = sorted(config.CORTES_VACUNO)[0]
    cid = ar.create(db, ar.AsadoInput(**{**asado("Bifes con corte", [bifes], "Gas").__dict__, "cortes": [corte]}), actor, s.puntos)
    check("... and an asado with it now keeps its cuts",
          db.execute("SELECT corte FROM asado_cortes WHERE asado_id = ?", (cid,)).fetchone() is not None)
    admin.post("/backoffice/puntos/guardar", data=editar(admin, "carne", abre={bifes: False}))
    check("... switched back off again", bifes not in settings_as_config().CATEGORIAS_CON_DESPIECE)

    # Leave the settings as they started for the later sections (the
    # browser sweep reads them): Gas back to 0,7. The added option stays.
    admin.post("/backoffice/puntos/guardar", data=editar(admin, "coccion", pesos={"Gas": "0,7"}))
    check("Gas restored to 0,7 (the log has every step)", cat("coccion", "Gas").peso == 0.7)
    db.close()

    # --- the migration itself, on a pre-backoffice accounts.db ---------
    old = os.path.join(tmp, "old_accounts.db")
    conn = sqlite3.connect(old)
    conn.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
        INSERT INTO accounts (username, password_hash, created_at) VALUES ('nico', 'x', '2026-01-01 00:00:00');
    """)
    conn.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc1 = mig.main(old)
        rc2 = mig.main(old)
        rc_group = mig.main(os.path.join(tmp, "groups", "grupo-b.db"))
    out = quiet.getvalue()
    conn = connect_existing(old)
    seeded = {(r["variable"], r["nombre"]): r["peso"] for r in conn.execute("SELECT * FROM categorias")}
    staff_col = conn.execute("SELECT is_staff FROM accounts").fetchone()[0]
    conn.close()
    check("migration on an old accounts.db -> OK, then a no-op the second time",
          rc1 == 0 and rc2 == 0 and "ALREADY present" in out, out[-400:])
    check("... it fills categorias with exactly config.py's last values",
          seeded == {(v, n): p for v, n, p, _i, _a in mig.VALORES_INICIALES})
    check("... existing logins get is_staff = 0", staff_col == 0)
    check("... and it refuses a GROUP file (it's an accounts.db migration)", rc_group == 1)
    compare = sqlite3.connect(":memory:")
    compare.executescript((REPO_ROOT / "db" / "accounts_schema.sql").read_text(encoding="utf-8"))
    fresh_cols = {t: [c[1] for c in compare.execute(f"PRAGMA table_info({t})")] for t in ("categorias", "ajustes_registro")}
    conn = sqlite3.connect(old)
    migr_cols = {t: [c[1] for c in conn.execute(f"PRAGMA table_info({t})")] for t in ("categorias", "ajustes_registro")}
    conn.close()
    compare.close()
    check("migrated tables match accounts_schema.sql column for column", fresh_cols == migr_cols, f"{fresh_cols} vs {migr_cols}")


def run_backoffice_perfil(app_module, tmp, ids):
    """The backoffice's Perfil section: levels and badges are settings in
    accounts.db, edited by staff in two steps, logged, and - unlike the
    weights - applied to everyone's past at once (they're computed on
    every profile visit). Runs AFTER run_profile, on its group "grupo-p",
    where Ana has 11,4 points (level 2) and is the only one with 10
    asados."""
    from brasa import ajustes_perfil
    from brasa.commands import groups as manage_groups
    from migrations import m007_add_perfil_ajustes as mig
    from brasa.accounts import connect_existing

    section("20b. backoffice: levels and badges")
    flask_app = app_module.app

    def settings():
        conn = connect_existing(app_module.ACCOUNTS_DATABASE)
        try:
            return ajustes_perfil.cargar_niveles(conn), ajustes_perfil.cargar_insignias(conn)
        finally:
            conn.close()

    def log_rows():
        conn = connect_existing(app_module.ACCOUNTS_DATABASE)
        try:
            return conn.execute("SELECT objeto, campo, antes, despues FROM ajustes_registro "
                                "WHERE seccion = 'Perfil' ORDER BY id").fetchall()
        finally:
            conn.close()

    # --- who gets in: the same 404 as the rest of the backoffice ---
    ana = flask_app.test_client()
    login(ana, "ana_p", "pw-p")
    for method, url in (("GET", "/backoffice/perfil"), ("POST", "/backoffice/perfil/revisar"),
                        ("POST", "/backoffice/perfil/guardar")):
        resp = ana.get(url) if method == "GET" else ana.post(url, data={"csrf_token": csrf(ana)})
        check(f"non-staff gets 404 for {method} {url}", resp.status_code == 404, f"got {resp.status_code}")
    with contextlib.redirect_stdout(io.StringIO()):
        manage_groups.set_staff("ana_p", "on")

    page = ana.get("/backoffice/perfil")
    html = page.get_data(as_text=True)
    niveles, insignias = settings()
    check("staff: /backoffice/perfil lists every level and badge",
          page.status_code == 200 and all(n.nombre in html for n in niveles)
          and all(i.nombre in html for i in insignias))
    check("the backoffice menu links to Perfil", 'href="/backoffice/perfil"' in html)

    by_name = {n.nombre: n for n in niveles}

    def niveles_form(**cambios):
        """The levels table as the page would submit it, with `cambios`
        ({level name: (new name, new desde, borrar)}) applied."""
        data = {"csrf_token": csrf(ana), "que": "niveles", "accion": "editar", "filas": []}
        for n in settings()[0]:
            nombre, desde, borrar = cambios.get(n.nombre, (n.nombre, ajustes_perfil.fmt_desde(n.desde), False))
            data["filas"].append(str(n.id))
            data[f"nombre-{n.id}"] = nombre
            data[f"desde-{n.id}"] = desde
            if borrar:
                data[f"borrar-{n.id}"] = "1"
        return data

    def level_on_profile():
        return re.search(r"Nivel (\d+)", ana.get("/perfil").get_data(as_text=True))

    before = level_on_profile()
    check("Ana starts on level 2 (11,4 points)", before and before.group(1) == "2",
          before.group(0) if before else "no 'Nivel N' on the page")

    # --- step 1 writes nothing; step 2 writes, logs, and applies to the past ---
    form = niveles_form(**{"Parrillero": ("Parrillero", "11", False)})
    review = ana.post("/backoffice/perfil/revisar", data=form)
    rhtml = review.get_data(as_text=True)
    check("Revisar shows old -> new and says it applies backwards, writing nothing",
          review.status_code == 200 and "25" in rhtml and "11" in rhtml and "hacia atrás" in rhtml
          and settings()[0][2].desde == 25)
    check("the confirmation posts to the Perfil save, Cancelar back to Perfil",
          'action="/backoffice/perfil/guardar"' in rhtml and 'href="/backoffice/perfil"' in rhtml)
    saved = ana.post("/backoffice/perfil/guardar", data=form)
    check("Confirmar saves and goes back to Perfil",
          saved.status_code == 302 and "/backoffice/perfil" in saved.headers["Location"])
    after = level_on_profile()
    check("lowering Parrillero to 11 points makes Ana a Parrillero at once (computed, not stored)",
          after and after.group(1) == "3", after.group(0) if after else "")
    check("the change is in the backoffice log, under Perfil",
          any(r["objeto"] == "Nivel · Parrillero" and r["antes"] == "25" and r["despues"] == "11" for r in log_rows()))

    # --- the rules a list of levels keeps ---
    def refused(form, why):
        resp = ana.post("/backoffice/perfil/revisar", data=form)
        check(f"refused: {why}", resp.status_code == 302 and "error=" in resp.headers["Location"],
              resp.headers.get("Location", str(resp.status_code)))

    refused(niveles_form(**{"Aprendiz": ("Aprendiz", "1", False)}), "the lowest level not starting at 0")
    refused(niveles_form(**{"Aprendiz": ("Aprendiz", "0", True)}), "removing the 0-point level")
    refused(niveles_form(**{"Parrillero": ("Parrillero", "10", False)}), "two levels starting at the same points")
    refused(niveles_form(**{"Parrillero": ("Parrillero", "abc", False)}), "a threshold that isn't a number")
    refused(niveles_form(**{"Parrillero": ("Parrillero", "1,234", False)}), "more than 2 decimals")
    refused(niveles_form(**{"Parrillero": ("", "11", False)}), "an empty name")

    # Swapping two thresholds: `desde` is UNIQUE and SQLite checks it per
    # statement, so a naive one-by-one UPDATE collides half-way.
    swap = niveles_form(**{"Ayudante de fuego": ("Ayudante de fuego", "11", False),
                           "Parrillero": ("Parrillero", "10", False)})
    resp = ana.post("/backoffice/perfil/guardar", data=swap)
    desdes = {n.nombre: n.desde for n in settings()[0]}
    check("swapping two levels' thresholds saves (no UNIQUE collision half-way)",
          resp.status_code == 302 and "error=" not in resp.headers["Location"]
          and desdes["Ayudante de fuego"] == 11 and desdes["Parrillero"] == 10, str(desdes))
    # Put the starting values back, also through the page; a comma works.
    ana.post("/backoffice/perfil/guardar", data=niveles_form(**{
        "Ayudante de fuego": ("Ayudante de fuego", "10", False), "Parrillero": ("Parrillero", "25,0", False)}))
    check("back to 0 / 10 / 25 / 50 / 100 (and '25,0' with a comma is 25)",
          [n.desde for n in settings()[0]] == [0, 10, 25, 50, 100])

    # Add a level, then remove it.
    ana.post("/backoffice/perfil/guardar", data={"csrf_token": csrf(ana), "que": "niveles",
                                                 "accion": "nuevo", "nombre": "Brasero", "desde": "5"})
    nombres = [n.nombre for n in settings()[0]]
    check("a new level slots in by its points (Brasero at 5 is level 2)", nombres[1] == "Brasero", str(nombres))
    ana.post("/backoffice/perfil/guardar", data=niveles_form(**{"Brasero": ("Brasero", "5", True)}))
    check("a level can be removed", "Brasero" not in [n.nombre for n in settings()[0]])

    # --- badges ---
    def insignias_form(**cambios):
        """The badges table as submitted, with `cambios` ({id: {field: value}})."""
        data = {"csrf_token": csrf(ana), "que": "insignias", "accion": "editar", "filas": []}
        for i in settings()[1]:
            c = cambios.get(i.id, {})
            data["filas"].append(i.id)
            data[f"nombre-{i.id}"] = c.get("nombre", i.nombre)
            data[f"meta-{i.id}"] = c.get("meta", str(i.meta))
            data[f"medalla-{i.id}"] = c.get("medalla", i.medalla)
            data[f"icono-{i.id}"] = c.get("icono", i.icono)
            if c.get("activa", i.activa):
                data[f"activa-{i.id}"] = "1"
        return data

    def badge_earned(name):
        """Is Ana's badge `name` shown as earned on her profile?"""
        page = ana.get("/perfil").get_data(as_text=True)
        m = re.search(r'<dialog class="sheet" id="sheet-badge-ten_asados".*?</dialog>', page, re.S)
        return m and "Ganada" in m.group(0)

    check("Ana has 'Diez asados' to begin with", badge_earned("Diez asados"))
    ana.post("/backoffice/perfil/guardar", data=insignias_form(ten_asados={"meta": "500"}))
    check("raising its goal to 500 takes it away (computed on every visit)", not badge_earned("Diez asados"))
    ana.post("/backoffice/perfil/guardar", data=insignias_form(ten_asados={"meta": "10"}))
    check("and back to 10 gives it back", badge_earned("Diez asados"))

    refused(insignias_form(ten_asados={"meta": "0"}), "a goal of 0")
    refused(insignias_form(ten_asados={"meta": "2.5"}), "a goal that isn't a whole number")
    refused(insignias_form(one_year={"meta": "51"}), "more than 50 years")
    refused(insignias_form(ten_asados={"nombre": "Primer asado"}), "two badges with the same name")
    refused(insignias_form(ten_asados={"icono": "<script>"}), "an icon not on the list")
    refused(insignias_form(ten_asados={"medalla": "platinum"}), "an unknown medal")

    ana.post("/backoffice/perfil/guardar", data=insignias_form(photographer={"activa": False}))
    page = ana.get("/perfil").get_data(as_text=True)
    check("a retired badge leaves the profile (and its '?' list)",
          "sheet-badge-photographer" not in page and "Ojo de fotógrafo" not in page)
    ana.post("/backoffice/perfil/guardar", data=insignias_form(photographer={"activa": True}))
    check("reactivated, it's back", "sheet-badge-photographer" in ana.get("/perfil").get_data(as_text=True))

    ana.post("/backoffice/perfil/guardar", data={"csrf_token": csrf(ana), "que": "insignias", "accion": "nueva",
                                                 "tipo": "asados", "nombre": "Tres asados", "meta": "3",
                                                 "medalla": "bronze", "icono": "users"})
    nueva = [i for i in settings()[1] if i.nombre == "Tres asados"]
    page = ana.get("/perfil").get_data(as_text=True)
    check("a new badge is added, listed last, and shows on the profile with its rule",
          len(nueva) == 1 and settings()[1][-1].nombre == "Tres asados"
          and "Tres asados" in page and "Se gana con 3 asados confirmados." in page)

    # --- the migration, on an accounts.db from before it ---
    old = os.path.join(tmp, "accounts-before-perfil.db")
    shutil.copy(app_module.ACCOUNTS_DATABASE, old)
    conn = sqlite3.connect(old)
    conn.execute("DROP TABLE niveles")
    conn.execute("DROP TABLE insignias")
    conn.commit()
    conn.close()
    with contextlib.redirect_stdout(io.StringIO()) as out1:
        rc1 = mig.main(old)
    with contextlib.redirect_stdout(io.StringIO()) as out2:
        rc2 = mig.main(old)
    conn = sqlite3.connect(old)
    counts = (conn.execute("SELECT COUNT(*) FROM niveles").fetchone()[0],
              conn.execute("SELECT COUNT(*) FROM insignias").fetchone()[0])
    conn.close()
    check("m007_add_perfil_ajustes.py creates and seeds both tables (5 levels, 12 badges)",
          counts == (5, 12) and "Migration OK" in out1.getvalue(), out1.getvalue()[-300:])
    check("run again: changes nothing", "ALREADY" in out2.getvalue() and counts == (5, 12), out2.getvalue()[-300:])

    with contextlib.redirect_stdout(io.StringIO()):
        manage_groups.set_staff("ana_p", "off")


def run_profile(app_module, tmp, ids):
    """The profile page (issue #34): levels, points, position with its
    tie-breaks, the 12 badges with their dates and rarity, the timeline,
    "Comparte parrilla con", and the routes (own / other / view-as-group /
    404 across groups). Built on its OWN throwaway group, "grupo-p", with
    a story whose every number is known in advance."""
    import datetime as dt
    from brasa import config
    w = settings_as_config()   # the weights live in accounts.db since 3.3.0
    from brasa import badges
    from brasa import profiles
    from brasa import asado_record as ar
    from brasa.commands import groups as manage_groups
    from brasa.accounts import connect_existing, create_member_account, find_group_by_slug
    from werkzeug.security import generate_password_hash

    from brasa import ajustes_perfil

    section("20. profile (issue #34)")

    # Levels and badges live in accounts.db since the backoffice's Perfil
    # section (Dec 2026), like the weights: read them from the THROWAWAY
    # site's accounts.db, seeded by `manage.py create-group` with the starting
    # values (m007_add_perfil_ajustes.py).
    settings_db = connect_existing(sys.modules["app"].ACCOUNTS_DATABASE)
    LEVELS = profiles.levels_from(ajustes_perfil.cargar_niveles(settings_db))
    BADGES = badges.badges_from(ajustes_perfil.cargar_insignias(settings_db, incluir_retiradas=False))
    settings_db.close()

    def level_for(points):
        return profiles.level_for(points, LEVELS)

    # --- levels and formatting, no database ---
    check("the starting levels: 0 / 10 / 25 / 50 / 100 points",
          [l[2] for l in LEVELS] == [0, 10, 25, 50, 100], str(LEVELS))
    check("the 'a cargo del fuego' role is a real Rol", config.FIRE_ROLE in w.ROL_WEIGHTS)
    check("0 points -> level 1 (Aprendiz)", level_for(0)["number"] == 1)
    check("just under a threshold stays on the level below", level_for(9.99)["number"] == 1)
    check("exactly on a threshold reaches it", level_for(10)["number"] == 2)
    top = level_for(1000)
    check("past the last threshold: last level, full bar, nothing missing",
          top["number"] == LEVELS[-1][0] and top["progress"] == 1.0 and top["missing"] == 0)
    check("points are shown with one decimal and a comma (11,4)", __import__("brasa.formatting", fromlist=["points"]).points(11.4) == "11,4")
    check("29 February + 1 year -> 28 February", badges.add_years(dt.date(2024, 2, 29), 1) == dt.date(2025, 2, 28))
    # A timestamp is the CHILE date of that moment, not the server's
    # (UTC on PythonAnywhere): 02:00 UTC on 1 January is still 31
    # December in Chile.
    check("timestamps become Chile's date (02:00 UTC on 1 Jan -> 31 Dec)",
          badges.timestamp_date("2026-01-01T02:00:00+00:00") == dt.date(2025, 12, 31))
    # No arrival date at all: the tenure clock hasn't started, so there's
    # no honest "Le falta 1 día" - the sheet shows the rule instead.
    empty = {b["id"]: b for b in badges.compute({"participations": [], "cuts": [], "photos": []}, None, ar.today(), BADGES)}
    check("no arrival date -> tenure badges say nothing about days missing",
          empty["one_year"]["missing_text"] is None and not empty["one_year"]["earned"]
          and empty["one_year"]["progress"] == 0, str(empty["one_year"]))

    # --- the badge definitions themselves ---
    icons = (REPO_ROOT / "templates" / "_icons.html").read_text(encoding="utf-8")
    check("twelve starting badges, each id once", len(BADGES) == 12 and len({b.id for b in BADGES}) == 12)
    check("every badge's tier is gold, silver or bronze", all(b.tier in badges.TIER_LABELS for b in BADGES))
    missing = [i for i in ajustes_perfil.ICONOS if f'name == "{i}"' not in icons]
    check("every icon the backoffice offers exists in _icons.html", not missing, f"missing: {missing}")
    # The badge texts are now BUILT from (tipo, meta) instead of typed out
    # per badge. With the starting goals they must read exactly as the
    # twelve hand-written ones did (issue #34's wording).
    reglas = {b.id: b.rule for b in BADGES}
    check("badge rules are built word for word as before",
          reglas.get("first_asado") == "Se gana con el primer asado confirmado."
          and reglas.get("ten_asados") == "Se gana con 10 asados confirmados."
          and reglas.get("one_year") == 'Se gana al cumplir un año en Brasa.', str(reglas))

    # --- a group with a known story ---
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        manage_groups.create("grupo-p", "Grupo P", "ana_p", "pw-p", "Ana Asadora")
    accounts_db = connect_existing("accounts.db")
    group = find_group_by_slug(accounts_db, "grupo-p")
    db = connect_existing(os.path.join(tmp, "groups", "grupo-p.db"))
    ana = db.execute("SELECT id FROM users WHERE username = 'ana_p'").fetchone()["id"]
    _, beto = create_member_account(accounts_db, db, group["id"], "beto_p", generate_password_hash("pw"), "Beto", "normal")
    _, caro = create_member_account(accounts_db, db, group["id"], "caro_p", generate_password_hash("pw"), "Caro Díaz", "normal")

    today = ar.today()
    # Account dates: Ana 400 days ago (one anniversary passed, not two);
    # Caro's account older than Beto's (the tie-break); Beto's created
    # TODAY although he's been to asados for a year (his arrival must be
    # his first asado, not the account - the v2.0 migration problem).
    def set_created(username, day):
        accounts_db.execute("UPDATE accounts SET created_at = ? WHERE username = ?",
                            (day.isoformat() + " 12:00:00", username))
    ana_since = today - dt.timedelta(days=400)
    set_created("ana_p", ana_since)
    set_created("caro_p", today - dt.timedelta(days=300))
    set_created("beto_p", today)
    accounts_db.commit()

    # 12 asados on the 1st of each of the last 12 months (k=0 is this
    # month). Every weight 1, so Asador = 1.0 point, Comensal = 0.7.
    def month_start(k):
        y, m = today.year, today.month - k
        while m < 1:
            m += 12
            y -= 1
        return dt.date(y, m, 1)

    beef = w.CATEGORIAS_CON_DESPIECE[0]
    full = lambda d: max(d, key=d.get)
    coccion, superficie, local = full(w.COCCION_WEIGHTS), full(w.SUPERFICIE_WEIGHTS), full(w.LOCAL_WEIGHTS)
    asador, comensal = config.FIRE_ROLE, "Comensal"
    cuts = {6: ["Lomo Vetado"], 5: ["Lomo Vetado", "Entraña"], 4: ["Malaya"], 3: ["Plateada"], 2: ["Palanca"]}
    places = {11: "Casa Uno", 10: "  casa   uno ", 9: "Quincho Dos", 8: "Parque Tres", 7: "Playa Cuatro", 6: "Campo Cinco"}
    actor = ar.Actor(user_id=ana, name="Ana Asadora")
    asado_ids = {}
    for k in range(11, -1, -1):
        people = [(ana, asador if k <= 9 else comensal)]
        if k >= 10:
            people += [(beto, comensal), (caro, comensal)]
        asado_ids[k] = ar.create(db, ar.AsadoInput(
            date=month_start(k).isoformat(), nombre=f"Asado mes {k}", tipos_carne=[beef],
            coccion=coccion, superficie=superficie, local=local, participants=people,
            cortes=cuts.get(k, []), location=places.get(k, "")), actor, w.puntos)
    # A PLANNED asado with Ana in charge: must not count anywhere.
    ar.create(db, ar.AsadoInput(
        date=(today + dt.timedelta(days=20)).isoformat(), nombre="Asado planificado", tipos_carne=[beef],
        coccion=coccion, superficie=superficie, local=local, participants=[(ana, asador)],
        cortes=["Filete", "Abastero", "Asiento", "Ganso", "Posta Rosada"], location="Lugar Planificado"), actor, w.puntos)
    # Beto uploads 10 photos to a confirmed asado (straight into the
    # table: the upload itself is section 14's business).
    for n in range(10):
        db.execute("INSERT INTO asado_fotos (asado_id, public_id, width, height, added_by, added_at) VALUES (?, ?, 1, 1, ?, ?)",
                   (asado_ids[11], f"brasa/dev/grupo-p/foto{n}", beto, f"{month_start(11).isoformat()} 10:0{n}:00"))
    db.commit()

    p = profiles.build(db, accounts_db, group, ana, today)
    bt = profiles.build(db, accounts_db, group, beto, today)
    cr = profiles.build(db, accounts_db, group, caro, today)
    by_id = lambda prof: {b["id"]: b for b in prof["badges"]}
    ia, ib, ic = by_id(p), by_id(bt), by_id(cr)

    # Exact equality on purpose: the total is rounded once in
    # group_stats(), so a float sum like 11.399999999999999 can't put
    # someone a level too low with "Te faltan 0,0".
    check("points: confirmed asados only (10 x 1.0 + 2 x 0.7 = 11.4), rounded exactly", p["points"] == 11.4, repr(p["points"]))
    check("asados: 12 (the planned one doesn't count)", p["asados"] == 12, str(p["asados"]))
    check("a cargo del fuego: 10 (the planned one doesn't count)", p["fire"] == 10, str(p["fire"]))
    check("points this month: only this month's asado (1.0)", p["points_month"] == 1.0, repr(p["points_month"]))
    check("level from the points: 11.4 -> level 2", p["level"]["number"] == 2, str(p["level"]))
    # A float SUM can land a hair under a threshold (9.999999999999998
    # instead of 10: older SQLite versions sum naively, newer ones
    # compensate). group_stats() rounds the total to 2 decimals so the
    # level never depends on that. Proven with a total that is
    # deliberately a hair under 10, in a tiny in-memory database with
    # just the columns group_stats() reads.
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.execute("CREATE TABLE asados (id INTEGER PRIMARY KEY, nombre TEXT, date TEXT, status TEXT)")
    mem.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    mem.execute("CREATE TABLE participations (user_id INTEGER, asado_id INTEGER, points REAL, rol TEXT)")
    mem.execute("INSERT INTO asados VALUES (1, 'Uno', '2020-01-01', 'confirmado')")
    mem.execute("INSERT INTO users VALUES (1, 'Ana')")
    mem.execute("INSERT INTO participations VALUES (1, 1, 9.999999999999998, 'Comensal')")
    rounded = profiles.group_stats(mem, today)[1]["points"]
    mem.close()
    check("a total a hair under a threshold is rounded first (9.999999999999998 -> 10.0, level 2)",
          rounded == 10.0 and level_for(rounded)["number"] == 2
          and level_for(9.999999999999998)["number"] == 1, repr(rounded))
    check("position: Ana 1st", p["position"] == 1, str(p["position"]))
    # Ties are SHARED (1, 2, 2, 4), like Resumen and the Wrapped - the
    # owner's call when this was merged (Dec 2026). Caro and Beto have
    # the same points and asados, and Caro's account is older: both are
    # still 2nd, nobody is 3rd.
    check("tie on points -> the place is shared (Caro 2nd, Beto 2nd), never broken by account age",
          cr["position"] == 2 and bt["position"] == 2, f"Caro {cr['position']}, Beto {bt['position']}")

    def earned_on(badge, k):
        return badge["earned"] and badge["date"] == month_start(k)
    check("Primer asado: dated on her first confirmed asado", earned_on(ia["first_asado"], 11))
    check("Diez asados: dated on the 10th", earned_on(ia["ten_asados"], 2))
    check("Bodas de plata not yet: 13 asados to go", not ia["silver_jubilee"]["earned"]
          and ia["silver_jubilee"]["missing_text"] == "13 asados", ia["silver_jubilee"]["missing_text"])
    check("Primer fuego / Mano firme: dated on the 1st and 10th time as Asador",
          earned_on(ia["first_fire"], 9) and earned_on(ia["steady_hand"], 0))
    check("Racha de brasas: completed in the 3rd month in a row", earned_on(ia["ember_streak"], 9))
    # Caro's only run (2 months in a row) ended 10 months ago: it can't
    # be extended, so it must not show as "Le falta 1 mes seguido".
    check("a streak that ended long ago counts as 0, not as the old run",
          not ic["ember_streak"]["earned"] and ic["ember_streak"]["progress"] == 0
          and ic["ember_streak"]["missing_text"] == "3 meses seguidos", str(ic["ember_streak"]["missing_text"]))
    check("Carnicero curioso: the 5th DISTINCT cut (a repeated cut doesn't count; the planned asado's cuts don't either)",
          earned_on(ia["curious_butcher"], 2), str(ia["curious_butcher"]["date"]))
    check("Trotamundos: 'Casa Uno' and '  casa   uno ' are ONE place",
          earned_on(ia["globetrotter"], 6), str(ia["globetrotter"]["date"]))
    check("Un año de brasas: dated on the anniversary; Dos años not yet",
          ia["one_year"]["date"] == badges.add_years(ana_since, 1) and not ia["two_years"]["earned"])
    check("Ojo de fotógrafo: Beto's 10th photo", ib["photographer"]["earned"] and not ia["photographer"]["earned"])
    check("arrival is the FIRST ASADO when the account is newer (v2.0 migration)",
          bt["arrival"] == month_start(11), str(bt["arrival"]))
    check("rarity: Primer asado 100% (all three), Diez asados 33% (only Ana)",
          ia["first_asado"]["rarity"] == 100 and ia["ten_asados"]["rarity"] == 33,
          f'{ia["first_asado"]["rarity"]} / {ia["ten_asados"]["rarity"]}')
    pending = [b for b in p["badges"] if not b["earned"]]
    check("the next badge is the unearned one with the most progress",
          p["next_badge"] is not None and p["next_badge"]["progress"] == max(b["progress"] for b in pending))
    check("the row shows at most the 4 most recent badges, newest first",
          len(p["recent_badges"]) == 4 and all(a["date"] >= b["date"] for a, b in zip(p["recent_badges"], p["recent_badges"][1:])))
    kinds = {m["kind"] for m in p["milestones"]}
    check("the timeline has arrival, first times, prizes and an anniversary, newest first",
          {"arrival", "first", "prize", "anniversary"} <= kinds
          and all(a["date"] >= b["date"] for a, b in zip(p["milestones"], p["milestones"][1:])), str(kinds))
    check("the first asado appears ONCE in the timeline (not as a milestone and again as a badge)",
          sum("primer asado" in m["text"].lower() for m in p["milestones"]) == 1)
    mates = [(m["name"], m["together"]) for m in p["grill_mates"]]
    check("Comparte parrilla con: Beto and Caro, 2 confirmed asados each", sorted(mates) == [("Beto", 2), ("Caro Díaz", 2)], str(mates))
    check("a member id that isn't in this group -> None (404)", profiles.build(db, accounts_db, group, 9999, today) is None)
    db.close()
    accounts_db.close()

    # --- over HTTP ---
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "ana_p", "pw-p")
    own = c.get("/perfil")
    html = own.get_data(as_text=True)
    check("GET /perfil -> 200", own.status_code == 200, f"got {own.status_code}")
    check("own profile: name, points, position and 'Lo que viene'",
          "Ana Asadora" in html and "11,4" in html and "1.º del grupo" in html and "profile-next" in html)
    check("own profile: 'Configuración' and 'Perfil público' buttons",
          ">Configuración<" in html.replace("</svg>", "") and "Perfil público" in html
          and "Editar perfil" not in html and "Ver como el grupo" not in html)
    # The two "?" buttons and the sheets they open (levels, badges): what
    # they explain comes from the SAME settings the page uses.
    check("a '?' beside the level and one beside Insignias, each opening its sheet",
          'data-opens="sheet-help-levels"' in html and 'data-opens="sheet-help-badges"' in html
          and 'id="sheet-help-levels"' in html and 'id="sheet-help-badges"' in html)
    check("the levels sheet lists every level with where it starts",
          all(name in html for _, name, _ in LEVELS) and "Leyenda de la brasa" in html)
    check("the badges sheet lists every active badge's rule",
          all(b.rule in html for b in BADGES))
    check("the login username never appears on a profile", "ana_p" not in html and "beto_p" not in html)
    check("one sheet per badge + El camino del fuego, each id once",
          html.count('<dialog class="sheet"') == len(BADGES) + 3
          and len(set(re.findall(r'<dialog class="sheet" id="([^"]+)"', html))) == len(BADGES) + 3)
    check("the navbar name links to your profile, marked current",
          re.search(r'href="/perfil"[^>]*class="nav-username nav-current', html) is not None)
    group_view = c.get("/perfil?vista=grupo").get_data(as_text=True)
    check("?vista=grupo: the banner, and NO 'Lo que viene' or own-only buttons",
          "Así te ve el grupo" in group_view and "profile-next" not in group_view
          and "Perfil público" not in group_view)
    other = c.get(f"/perfil/{beto}").get_data(as_text=True)
    check("someone else's profile: 'Invitar a un asado', no 'Lo que viene'",
          "Invitar a un asado" in other and "profile-next" not in other and "Beto" in other)
    check("/perfil/<your own id> -> redirects to /perfil",
          c.get(f"/perfil/{ana}").headers.get("Location", "").endswith("/perfil"))
    check("the old /usuario/<id> -> redirects to /perfil/<id>",
          c.get(f"/usuario/{beto}").headers.get("Location", "").endswith(f"/perfil/{beto}"))
    check("an unknown member -> 404", c.get("/perfil/9999").status_code == 404)
    outsider = flask_app.test_client()
    login(outsider, "admin_b", "pw-b")
    resp = outsider.get(f"/perfil/{caro}")
    check("another group's member -> 404, and nothing of theirs on the page",
          resp.status_code == 404 and "Caro" not in resp.get_data(as_text=True), f"got {resp.status_code}")
    check("anonymous /perfil -> login page", is_login_redirect(flask_app.test_client().get("/perfil")))

    # The navbar's "you're on your profile" colour must beat :visited.
    # Both rules are (0,2,0), so source ORDER decides: the current rule
    # has to come after the ":visited" one (a browser can't be asked,
    # since :visited colours can't be read back - CLAUDE.md).
    css_text = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    visited_at = css_text.find(".nav-username:visited")
    current_at = css_text.find(".nav-username.nav-current")
    check("navbar: the current-profile colour comes AFTER .nav-username:visited and repeats :visited",
          0 <= visited_at < current_at and ".nav-username.nav-current:visited" in css_text,
          f"visited at {visited_at}, current at {current_at}")

    # Contrast of the new colour pairs (BRAND.md section 2).
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    brand = dict(re.findall(r"--brasa-([a-z-]+):\s*(#[0-9A-Fa-f]{6})", css))
    for text, bg, floor in (("pergamino", "cobre-oscuro", 4.5), ("cobre-oscuro", "banda", 4.5),
                            ("cuero", "nogal", 4.5), ("pergamino", "cobre", 3.0), ("cobre", "pergamino", 3.0)):
        ratio = _contrast(brand[text], brand[bg])
        check(f"profile colours: {text} on {bg} >= {floor}:1", ratio >= floor, f"{ratio:.2f}:1")


# ---------------------------------------------------------------------
# BRAND (Brasa, 3.0.0 - issue #23): the rules in docs/brand/BRAND.md
# that a script can actually check. No browser needed.
# ---------------------------------------------------------------------


def _contrast(hex_a, hex_b):
    """WCAG 2.1 contrast ratio between two "#rrggbb" colours."""
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = lum(hex_a), lum(hex_b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def run_brand(app_module, tmp, ids):
    section("brand: Brasa (docs/brand/BRAND.md)")
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\n\}", css, re.S).group(1)
    brand = dict(re.findall(r"--brasa-([a-z-]+):\s*(#[0-9A-Fa-f]{6})", root))

    # 1. The brand colours in style.css are BRAND.md's, value for value.
    doc = (REPO_ROOT / "docs" / "brand" / "BRAND.md").read_text(encoding="utf-8")
    doc_tokens = dict(re.findall(r"`--brasa-([a-z-]+)`\s*\|[^|]*\|\s*`(#[0-9A-Fa-f]{6})`", doc))
    check("every --brasa-* colour in BRAND.md is in style.css with the same value",
          doc_tokens and all(brand.get(k, "").lower() == v.lower() for k, v in doc_tokens.items()),
          f"differs: {[k for k, v in doc_tokens.items() if brand.get(k, '').lower() != v.lower()]}")

    # 2. No hex colour outside :root - every rule goes through a role
    #    variable, so the palette can't silently fork. (Comments are
    #    stripped first: they may quote a colour to explain it.)
    body = re.sub(r"/\*.*?\*/", "", css.replace(root, ""), flags=re.S)
    stray = sorted(set(re.findall(r"#[0-9A-Fa-f]{3,8}\b", body)) - set())
    stray = [h for h in stray if not re.search(r"url\([^)]*" + re.escape(h), body)]
    check("no hard-coded hex colours in style.css outside :root", not stray, f"found {stray}")
    # The same rule for page-only stylesheets (static/wrapped.css, #39).
    # They have no :root of their own - every colour comes from style.css's
    # variables - so ANY hex in them is a stray.
    for extra in sorted((REPO_ROOT / "static").glob("*.css")):
        if extra.name == "style.css":
            continue
        extra_body = re.sub(r"/\*.*?\*/", "", extra.read_text(encoding="utf-8"), flags=re.S)
        extra_stray = sorted(set(re.findall(r"#[0-9A-Fa-f]{3,8}\b", extra_body)))
        check(f"no hard-coded hex colours in {extra.name}", not extra_stray, f"found {extra_stray}")
        check(f"no :root in {extra.name} (palette and type scale live in style.css only)",
              ":root" not in extra_body)
    check("no leftover gold or pre-3.0.0 fonts in style.css",
          "--color-gold" not in body and "EB Garamond" not in css and "'Inter'" not in css)

    # 3. Per-user colours: every slot readable on the cream page AND the
    #    cards (3:1 is the floor for a coloured mark), and none of them is
    #    the brand burgundy (which means "active" in this UI).
    for i, colour in enumerate(app_module.USER_COLOR_PALETTE, 1):
        on_page = _contrast(colour, brand["pergamino"])
        on_card = _contrast(colour, brand["papel"])
        check(f"per-user colour {i} ({colour}) is >= 3:1 on Pergamino and Papel",
              on_page >= 3 and on_card >= 3, f"{on_page:.2f}:1 / {on_card:.2f}:1")
    check("no per-user colour is the brand burgundy",
          brand["burdeo"].lower() not in [c.lower() for c in app_module.USER_COLOR_PALETTE])

    # 4. The logo files the app serves are the brand's masters, unchanged
    #    (BRAND.md: "never redraw the logo"). static/brand/ exists only
    #    because Flask doesn't serve docs/.
    served = sorted((REPO_ROOT / "static" / "brand").glob("*.svg"))
    check("static/brand/ holds at least one logo file", bool(served))
    for f in served:
        master = REPO_ROOT / "docs" / "brand" / "logo" / f.name
        check(f"static/brand/{f.name} is byte-identical to docs/brand/logo/{f.name}",
              master.exists() and master.read_bytes() == f.read_bytes(),
              "re-copy it from the master, never edit it by hand")

    # 5. The app calls itself Brasa, and every logo it references exists.
    c = app_module.app.test_client()
    page = c.get("/login").get_data(as_text=True)
    check("the login page's tab title is '... – Brasa'", re.search(r"<title>[^<]*– Brasa</title>", page) is not None)
    check("the login page shows the full Brasa logo", "brand/brasa-logo-burdeo.svg" in page)
    login(c, "admin_a", "pw-a")
    home = c.get("/").get_data(as_text=True)
    check("the header shows the B and the group's name (not a horizontal B + BRASA lockup)",
          "brand/brasa-isotipo-cuero.svg" in home and 'class="nav-group-name"' in home
          and "logotipo" not in home)
    for ref in sorted(set(re.findall(r"/static/(brand/[^\"']+\.svg|favicon\.svg)", page + home))):
        check(f"/static/{ref} is served", c.get(f"/static/{ref}").status_code == 200)


# ---------------------------------------------------------------------
# --real-copy: every page against a SNAPSHOT of the real data
# ---------------------------------------------------------------------
def run_real_copy(app_module, tmp):
    """Catches the bugs a two-row test site can't: a page that breaks on
    a NULL that only old imported rows have, a query that's fine with 1
    asado and slow with 300, a template choking on a long address.
    GET requests only, against copies - see the header."""
    section("real-copy: every page against a snapshot of your real data")
    src_accounts = REPO_ROOT / "accounts.db"
    if not src_accounts.exists():
        note("no accounts.db in the repo - nothing to copy (fresh checkout?)")
        return
    real = Path(tmp, "real")
    (real / "groups").mkdir(parents=True)

    def snapshot(src, dst):
        # Opened READ-ONLY (mode=ro) - the real file can't be written
        # through this connection even by mistake.
        s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
        d = sqlite3.connect(dst)
        s.backup(d)
        s.close()
        d.close()

    snapshot(src_accounts, real / "accounts.db")
    acc = sqlite3.connect(real / "accounts.db")
    acc.row_factory = sqlite3.Row
    groups = acc.execute("SELECT id, slug, name FROM asado_groups ORDER BY id").fetchall()
    for g_row in groups:
        snapshot(REPO_ROOT / "groups" / f"{g_row['slug']}.db", real / "groups" / f"{g_row['slug']}.db")

    # Run every migration on the COPIES first, exactly as a deploy does
    # (`python manage.py migrate` = migrations.run_all()). Without this,
    # a branch that adds a column would test new code against
    # old-shaped copies and fail on "no such column" even though the
    # deploy would be fine. The local REAL files are untouched either
    # way (the fingerprint check at the end proves it); migrate them
    # yourself when ready.
    import migrations
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc = migrations.run_all(accounts_path=str(real / "accounts.db"),
                                group_paths=[str(real / "groups" / f"{g['slug']}.db") for g in groups])
    check("every migration on the copies (accounts.db + every group) -> OK", rc == 0, quiet.getvalue()[-400:])

    app_module.ACCOUNTS_DATABASE = str(real / "accounts.db")
    app_module.GROUPS_DIR = str(real / "groups")
    app_module.BACKUP_ROOT = str(real / "backups")
    flask_app = app_module.app

    for g_row in groups:
        gdb = group_db(str(real), g_row["slug"])
        counts = {t: gdb.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("asados", "participations", "users")}
        print(f"  -- group '{g_row['name']}' ({g_row['slug']}): {counts}")
        # Log in WITHOUT a password: we don't know real passwords (and
        # shouldn't), so set the session's account_id directly - exactly
        # what login() itself stores - for one of the group's admins.
        m = acc.execute("""
            SELECT memberships.account_id, memberships.member_id FROM memberships
            WHERE group_id = ? ORDER BY id""", (g_row["id"],)).fetchall()
        admin_row = next((r for r in m if gdb.execute(
            "SELECT role FROM users WHERE id = ?", (r["member_id"],)).fetchone()["role"] == "admin"), m[0] if m else None)
        if admin_row is None:
            note(f"group {g_row['slug']} has no members - skipped")
            continue
        # Make that admin STAFF - on the COPY only - so the backoffice's
        # pages are rendered against the real settings too.
        acc.execute("UPDATE accounts SET is_staff = 1 WHERE id = ?", (admin_row["account_id"],))
        acc.commit()
        client = flask_app.test_client()
        with client.session_transaction() as s:
            s["account_id"] = admin_row["account_id"]

        newest = gdb.execute("SELECT id FROM asados ORDER BY date DESC, id DESC LIMIT 1").fetchone()
        oldest = gdb.execute("SELECT id FROM asados ORDER BY date ASC, id ASC LIMIT 1").fetchone()
        urls = []
        for rule in flask_app.url_map.iter_rules():
            if "GET" not in rule.methods or rule.endpoint in PUBLIC_ENDPOINTS or rule.arguments:
                continue
            urls.append(url_for_rule(flask_app, rule, {}))
        urls += [f"/?page={p}" for p in (2, 999)]
        urls += [f"/base-asados?page={p}" for p in (2, 999)]
        # The calendar (#5) on the first month with data, a month with
        # none, and a malformed ?mes= (which must fall back, not error).
        first = gdb.execute("SELECT MIN(date) FROM asados").fetchone()[0]
        urls += [f"/?mes={m}" for m in ((first or "2020-01")[:7], "1999-01", "garbage")]
        urls += [f"/resumen?sort={s}&dir={d}" for s, d in (("points", "asc"), ("1; DROP TABLE users--", "desc"))]
        for a in (newest, oldest):
            if a:
                urls.append(f"/asado/{a['id']}")
        # Every member's profile (#34). The logged-in member's own id
        # redirects to /perfil, so these follow redirects (only these:
        # following them everywhere would hide a bounce to /login).
        urls += [f"/perfil/{r['id']}" for r in gdb.execute("SELECT id FROM users")] + ["/perfil?vista=grupo"]
        for url in sorted(set(urls)):
            if url == "/wrapped":
                continue   # needs a date inside its window - done just below
            try:
                # /perfil/<own id> and /backoffice/ are redirects; follow them.
                resp = client.get(url, follow_redirects=url.startswith(("/perfil/", "/backoffice")))
                check(f"[{g_row['slug']}] GET {url} -> 200", resp.status_code == 200, f"got {resp.status_code}")
            except Exception as e:
                check(f"[{g_row['slug']}] GET {url} -> 200", False, f"raised {type(e).__name__}: {e}")
        # The Wrapped (#39) on the real data's shape: the newest year's
        # annual and semester Wrapped, and last year's annual one, with
        # "today" fixed inside each window.
        last = gdb.execute("SELECT MAX(date) FROM asados").fetchone()[0] or "2026-01-01"
        year = int(last[:4])
        for fake_today in (f"{year}-06-25", f"{year}-12-28", f"{year - 1}-12-28"):
            try:
                with wrapped_today(fake_today):
                    resp = client.get("/wrapped")
                check(f"[{g_row['slug']}] GET /wrapped (today = {fake_today}) -> 200",
                      resp.status_code == 200, f"got {resp.status_code}")
            except Exception as e:
                check(f"[{g_row['slug']}] GET /wrapped (today = {fake_today}) -> 200", False,
                      f"raised {type(e).__name__}: {e}")
        after = {t: gdb.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("asados", "participations", "users")}
        check(f"[{g_row['slug']}] row counts unchanged by browsing (GET never writes)", after == counts, f"{counts} -> {after}")
        gdb.close()
    acc.close()


# ---------------------------------------------------------------------
# --browser: Playwright layout sweep
# ---------------------------------------------------------------------
def run_browser(app_module, tmp):
    """The checks CLAUDE.md keeps doing by hand: no page-level sideways
    scroll at any width, and the navbar breakpoint still sitting where
    the links actually stop fitting. Each width gets a FRESH page.goto()
    - resizing an already-loaded page doesn't re-run inline scripts like
    the Resumen chart's isNarrow, which once made a sweep "pass" a bug it
    never actually tested (see CLAUDE.md)."""
    section("browser: layout sweep (Playwright)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        note("playwright not installed - `pip install playwright` then `playwright install chromium`")
        return
    from werkzeug.serving import make_server

    # Point the app back at the throwaway site and give it something to
    # show: a couple of asados so cards, tables and the chart all render.
    app_module.ACCOUNTS_DATABASE = os.path.join(tmp, "accounts.db")
    app_module.GROUPS_DIR = os.path.join(tmp, "groups")
    app_module.BACKUP_ROOT = os.path.join(tmp, "backups")
    seed_db = group_db(tmp, "grupo-a")
    has_asados = seed_db.execute("SELECT COUNT(*) FROM asados").fetchone()[0]
    seed_db.close()
    if not has_asados:
        config = settings_as_config()
        c = app_module.app.test_client()
        login(c, "admin_a", "pw-a")
        for i, date in enumerate(("2025-11-02", "2026-02-14", "2026-06-20")):
            c.post("/asado/new", data={
                "date": date, "nombre": f"Asado de prueba con un nombre bastante largo {i}",
                "tipo_carne": [list(config.TIPO_CARNE_WEIGHTS)[i]], "coccion": list(config.COCCION_WEIGHTS)[0],
                "superficie": list(config.SUPERFICIE_WEIGHTS)[0], "local": list(config.LOCAL_WEIGHTS)[0],
                "location": "Avenida Libertador Bernardo O'Higgins 1234, Santiago, Región Metropolitana, Chile",
                "latitude": "-33.44", "longitude": "-70.65", "people": "4",
                "participant_user_id": ["1", "2"], "participant_rol": list(config.ROL_WEIGHTS)[:2],
                "csrf_token": csrf(c), "form_token": form_token(c)})

    # Worst-case display name for every page in the sweep (see LONG_DISPLAY_NAME).
    name_db = group_db(tmp, "grupo-a")
    name_db.execute("UPDATE users SET name = ? WHERE username = 'admin_a'", (LONG_DISPLAY_NAME,))
    name_db.commit()
    name_db.close()
    acc = sqlite3.connect(os.path.join(tmp, "accounts.db"))
    acc.execute("UPDATE asado_groups SET name = ? WHERE slug = 'grupo-a'", (LONG_GROUP_NAME,))
    # Staff too (section 16 already made it so; said again here so this
    # sweep doesn't depend on that): the backoffice's pages are swept.
    acc.execute("UPDATE accounts SET is_staff = 1 WHERE username = 'admin_a'")
    acc.commit()
    acc.close()
    bp = navbar_breakpoint()
    widths = sorted(set(SWEEP_WIDTHS) | {bp, bp + 1})

    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    # Screenshots go in their OWN temp folder, outside the throwaway site,
    # so they survive its cleanup - they're for looking at afterwards.
    shots = Path(tempfile.mkdtemp(prefix="asados-smoke-shots-"))
    other_db = group_db(tmp, "grupo-a")
    other_member = other_db.execute("SELECT id FROM users WHERE username = 'normal_a'").fetchone()[0]
    other_db.close()
    pages = ["/", "/asado/new", "/resumen", "/base-asados", "/ubicaciones", "/config", "/actividad", "/cortes",
             "/herramientas", "/calculadora", "/perfil", "/perfil?vista=grupo", f"/perfil/{other_member}",
             "/backoffice/puntos", "/backoffice/perfil", "/backoffice/registro"]

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                note("chromium not installed for Playwright - run `playwright install chromium`", str(e).splitlines()[0])
                return
            ctx = browser.new_context()
            page = ctx.new_page()
            page.goto(base + "/login")
            page.fill('input[name="username"]', "admin_a")
            page.fill('input[name="password"]', "pw-a")
            page.click('button[type="submit"], input[type="submit"]')
            page.wait_for_load_state("networkidle")

            for width in widths:
                page.set_viewport_size({"width": width, "height": 900})
                for path in pages:
                    page.goto(base + path, wait_until="networkidle")
                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    check(f"{width}px {path}: no page-level sideways scroll", overflow <= 0, f"{overflow}px too wide")
                    if width in (375, 1600):
                        page.screenshot(path=str(shots / f"{width}{re.sub(r'[/?=]', '_', path) or '_home'}.png"), full_page=True)
                if width in (bp, bp + 1):
                    page.goto(base + "/", wait_until="networkidle")
                    toggle = page.is_visible(".nav-toggle")
                    height = page.evaluate("document.querySelector('.navbar').getBoundingClientRect().height")
                    # A row can stay "one row" while a label quietly breaks
                    # onto two lines INSIDE its own link (3.0.0: measured
                    # 77px, under the 80px limit, with "Añadir Asado"
                    # wrapped). So also require every link to be the same
                    # height - a wrapped label makes its link taller.
                    link_heights = page.evaluate(
                        "[...document.querySelectorAll('.navbar-right .nav-link')]"
                        ".map(e => e.getBoundingClientRect().height)")
                    spread = max(link_heights) - min(link_heights) if link_heights else 0
                    if width == bp + 1:
                        check(f"{width}px (just above the breakpoint), longest names: links in one row, no label wrapped",
                              not toggle and height < 80 and spread < 2,
                              f"toggle visible={toggle}, navbar {height:.0f}px, link heights differ by {spread:.0f}px"
                              " - re-measure the breakpoint (see style.css)")
                    else:
                        check(f"{width}px (the breakpoint): hamburger menu takes over", toggle,
                              f"the {bp}px media query isn't applying")

            # --- Resumen's "Ver la temporada" replay (#25) ---
            # Only a browser runs it. grupo-a's asados span Nov 2025 to Jun
            # 2026, so there are months to replay. Play, pause, then "Hoy":
            # the list must come back exactly as the server drew it, and
            # nothing may throw.
            js_errors = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            page.set_viewport_size({"width": 390, "height": 900})
            page.goto(base + "/resumen", wait_until="networkidle")
            names_now = lambda: page.eval_on_selector_all(".ranking-name", "els => els.map(e => e.textContent.trim())")
            served = names_now()
            check("replay: its controls appear once the script runs", page.is_visible("#ranking-player"))
            page.click("#ranking-play")
            page.wait_for_timeout(400)
            check("replay: playing starts from the first month",
                  page.eval_on_selector("#ranking-scrub", "el => Number(el.value)") < 2
                  and page.eval_on_selector("#ranking-list", "el => el.classList.contains('is-replaying')"))
            page.click("#ranking-play")  # pause
            check("replay: the button says 'Ver la temporada' again after pausing",
                  "Ver la temporada" in page.inner_text("#ranking-play"))
            page.click("#ranking-today")
            page.wait_for_timeout(700)
            check("replay: 'Hoy' puts back exactly the server's order and gaps",
                  names_now() == served
                  and not page.eval_on_selector("#ranking-list", "el => el.classList.contains('is-replaying')"))
            check("replay: no JavaScript errors", not js_errors, "; ".join(js_errors))

            # --- Stored XSS through a display name (fixed in 2.1.0) ---
            # Every member can set their own display name, so it's the
            # one piece of user text that reaches EVERY page. The asado
            # form's live points preview once glued it into innerHTML.
            # A real browser is the only way to test this: Jinja's
            # escaping is server-side, but the bug was in JavaScript.
            payload = '<img src=x onerror="window.__xss=1">'
            name_db = group_db(tmp, "grupo-a")
            name_db.execute("UPDATE users SET name = ? WHERE username = 'normal_a'", (payload,))
            normal_id = name_db.execute("SELECT id FROM users WHERE username = 'normal_a'").fetchone()[0]
            name_db.commit()
            name_db.close()
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + "/asado/new", wait_until="networkidle")
            page.select_option("select[name='participant_user_id']", str(normal_id))
            page.wait_for_timeout(300)  # let the points preview rebuild
            preview = page.evaluate("document.getElementById('points-summary').textContent")
            check("display name with markup shows as TEXT in the points preview",
                  payload in preview, f"preview text was: {preview[:120]!r}")
            for path in ("/asado/new", "/", "/resumen", f"/perfil/{normal_id}", "/perfil", "/base-asados", "/config"):
                page.goto(base + path, wait_until="networkidle")
                if path == "/asado/new":
                    page.select_option("select[name='participant_user_id']", str(normal_id))
                    page.wait_for_timeout(300)
                fired = page.evaluate("window.__xss === 1")
                check(f"no script runs from a display name on {path}", not fired,
                      "a display name was inserted as HTML - stored XSS")
            # --- Photo upload, end to end in a real browser (issue #28) ---
            # The browser half is the riskiest part (shrinking, signing,
            # uploading, auto-saving) and only a browser can run it.
            # Playwright PLAYS Cloudinary: requests to api.cloudinary.com
            # are answered here, never sent. The test photo is 3000x2000
            # with a GPS location planted in its EXIF; what "arrives at
            # Cloudinary" must be <= 2000px and carry no GPS.
            from brasa import fotos
            from PIL import Image
            secret = "smoke-browser-secret"
            cfg_path = os.path.join(tmp, "cloudinary-browser.txt")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("cloud_name = smoke\napi_key = 1\napi_secret = " + secret + "\n")
            original_config_file = fotos.CONFIG_FILE
            fotos.CONFIG_FILE = cfg_path
            received = []

            def fake_cloudinary(route):
                body = route.request.post_data_buffer or b""
                pid = re.search(rb'name="public_id"\r\n\r\n([^\r]+)', body).group(1).decode()
                start = body.index(b"\xff\xd8")            # the JPEG inside the multipart body
                end = body.rindex(b"\xff\xd9") + 2
                received.append(body[start:end])
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "public_id": pid, "version": 1764350000, "width": 2000, "height": 1333,
                    "signature": fotos.sign({"public_id": pid, "version": "1764350000"}, secret)}))

            # A tiny PNG for every photo URL, so the gallery renders offline.
            tiny = io.BytesIO()
            Image.new("RGB", (4, 4), (150, 70, 40)).save(tiny, "PNG")
            page.route("https://api.cloudinary.com/**", fake_cloudinary)
            page.route("https://res.cloudinary.com/**", lambda route: route.fulfill(status=200, content_type="image/png", body=tiny.getvalue()))

            photo_path = os.path.join(tmp, "foto-con-gps.jpg")
            img = Image.new("RGB", (3000, 2000), (180, 90, 40))
            exif = Image.Exif()
            exif[0x8825] = {1: "S", 2: (33.0, 26.0, 0.0), 3: "W", 4: (70.0, 39.0, 0.0)}  # GPSInfo: Santiago
            img.save(photo_path, "JPEG", exif=exif)
            check("the test photo really carries a GPS location before upload",
                  0x8825 in Image.open(photo_path).getexif())

            target = group_db(tmp, "grupo-a").execute("SELECT id FROM asados ORDER BY id LIMIT 1").fetchone()[0]
            before = group_db(tmp, "grupo-a").execute("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", (target,)).fetchone()[0]
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + f"/asado/{target}", wait_until="networkidle")
            with page.expect_navigation(timeout=20000):  # the picker submits by itself once uploaded
                page.set_input_files("#foto-choose-input", photo_path)
            after = group_db(tmp, "grupo-a").execute("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", (target,)).fetchone()[0]
            check("choosing a photo on an asado's page uploads it and saves it (1 new row)", after == before + 1,
                  f"{before} -> {after}")
            check("...and the page says so", "Foto añadida" in page.content())
            if received:
                arrived = Image.open(io.BytesIO(received[0]))
                check("what reached 'Cloudinary' was shrunk to at most 2000px", max(arrived.size) <= 2000, str(arrived.size))
                check("...and carries NO GPS location (EXIF dropped by the browser)",
                      0x8825 not in arrived.getexif())
            else:
                check("the browser sent the photo to 'Cloudinary'", False, "no upload was intercepted")
            check("the gallery now shows the photo", page.locator(".galeria-tile").count() >= 1)
            fotos.CONFIG_FILE = original_config_file
            page.unroute("https://api.cloudinary.com/**")
            page.unroute("https://res.cloudinary.com/**")

            # --- Profile bottom sheets (issue #34) ---
            # A <dialog> only opens, closes on Esc and closes on a tap
            # outside in a real browser; the test client can't see that.
            for width in (320, 375, 1280):
                page.set_viewport_size({"width": width, "height": 800})
                page.goto(base + "/perfil", wait_until="networkidle")
                page.click(".profile-rank")
                page.wait_for_timeout(400)  # the sheet slides up for 0.22s; measure where it LANDS
                is_open = page.evaluate("document.getElementById('sheet-path').open")
                box = page.evaluate("(() => { const r = document.querySelector('#sheet-path').getBoundingClientRect();"
                                    " return [r.left, r.right, r.bottom]; })()")
                check(f"{width}px: tapping the rank opens 'El camino del fuego' as a sheet at the bottom",
                      is_open and box[0] >= -1 and box[1] <= width + 1 and abs(box[2] - 800) <= 2, f"open={is_open}, box={box}")
                page.keyboard.press("Escape")
                check(f"{width}px: Esc closes the sheet",
                      not page.evaluate("document.getElementById('sheet-path').open"))
                page.click(".medal-row .medal-button")
                opened = page.evaluate("[...document.querySelectorAll('dialog.sheet')].filter(d => d.open).length")
                page.mouse.click(width // 2, 10)   # the dimmed page above the sheet
                still = page.evaluate("[...document.querySelectorAll('dialog.sheet')].filter(d => d.open).length")
                check(f"{width}px: a badge opens its sheet, and a tap outside closes it",
                      opened == 1 and still == 0, f"open before={opened}, after={still}")
            browser.close()
    finally:
        server.shutdown()
    print(f"  screenshots (375px and 1600px): {shots}")


# ---------------------------------------------------------------------
def run_kpis(app_module, tmp, ids):
    """Resumen's headline tiles (issue #1). A group of its own with a
    handful of asados whose answers are worked out by hand, so every tile
    is checked against a number decided here, not against the same SQL
    that produced it. The tiles' one filter is a person (?persona=); they
    ignore the table's Año/Semestre filters."""
    import datetime as dt
    config = settings_as_config()   # the weights live in accounts.db since 3.3.0
    from brasa.commands import groups as manage_groups
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing, create_member_account, find_group_by_slug, group_db_path
    from werkzeug.security import generate_password_hash

    section("18. Resumen headline tiles (issue #1)")
    D = dt.date.fromisoformat

    # --- the pure helpers ---
    check("_leaders([]) -> ([], 0)", app_module._leaders([]) == ([], 0))
    check("_leaders() keeps EVERY label tied for first",
          app_module._leaders([("a", 2), ("b", 2), ("c", 1)]) == (["a", "b"], 2))
    ls = app_module.longest_streak
    check("longest_streak([]) -> nothing", ls([]) == (0, None, None, 0))
    check("longest_streak(): two asados on one day are ONE day",
          ls(["2026-01-01", "2026-01-01"]) == (1, D("2026-01-01"), D("2026-01-01"), 1))
    check("longest_streak(): 3 consecutive days, order doesn't matter",
          ls(["2026-01-03", "2026-01-01", "2026-01-02", "2026-01-09"])[:3] == (3, D("2026-01-01"), D("2026-01-03")))
    check("longest_streak(): across a month end counts as consecutive",
          ls(["2026-01-31", "2026-02-01"])[0] == 2)
    check("longest_streak(): equal runs -> the MOST RECENT, and how many tie",
          ls(["2026-01-01", "2026-01-02", "2026-03-01", "2026-03-02"]) == (2, D("2026-03-01"), D("2026-03-02"), 2))

    # --- a group with known answers ---
    with contextlib.redirect_stdout(io.StringIO()):
        manage_groups.create("grupo-kpi", "Grupo KPI", "kpi_ana", "pw-k", "Ana")
    accounts_db = connect_existing("accounts.db")
    db = connect_existing(group_db_path("grupo-kpi"))
    db.row_factory = sqlite3.Row
    group = find_group_by_slug(accounts_db, "grupo-kpi")
    _, beto = create_member_account(accounts_db, db, group["id"], "kpi_beto",
                                    generate_password_hash("pw-b"), "Beto", "normal")
    ana = db.execute("SELECT id FROM users WHERE username = 'kpi_ana'").fetchone()["id"]
    actor = ar.Actor(user_id=ana, name="Ana")
    lena, _, gas = list(config.COCCION_WEIGHTS)       # "Leña y/o Carbón", "Ahumado", "Gas"
    beef = list(config.TIPO_CARNE_WEIGHTS)[0]
    asador, comensal = list(config.ROL_WEIGHTS)[0], list(config.ROL_WEIGHTS)[-1]
    sup, loc = list(config.SUPERFICIE_WEIGHTS)[0], list(config.LOCAL_WEIGHTS)[0]

    def make(day, coccion, participants):
        return ar.create(db, ar.AsadoInput(date=day, nombre=f"KPI {day}", tipos_carne=[beef], coccion=coccion,
                                           superficie=sup, local=loc, participants=participants), actor, config.puntos)

    # Sat 7, Sun 8, Mon 9 March 2026 (a 3-day group streak), Wed 12 Aug
    # 2026, Sun 4 May 2025.
    make("2026-03-07", lena, [(ana, asador), (beto, comensal)])
    make("2026-03-08", lena, [(ana, asador)])
    make("2026-03-09", gas, [(beto, asador)])
    make("2026-08-12", gas, [(ana, asador)])
    make("2025-05-04", gas, [(beto, asador)])
    # PLANNED asados that would change every answer if they counted (#17).
    future = (ar.today() + dt.timedelta(days=40)).isoformat()
    make(future, gas, [(beto, asador)])
    make((ar.today() + dt.timedelta(days=41)).isoformat(), gas, [(beto, asador)])
    today = ar.today()

    def own_points(member):
        return [r[0] for r in db.execute(
            "SELECT points FROM participations JOIN asados ON asados.id = asado_id "
            "WHERE status = 'confirmado' AND user_id = ?", (member,))]

    every = app_module.build_resumen_kpis(db)
    all_points = [r[0] for r in db.execute(
        "SELECT points FROM participations JOIN asados ON asados.id = asado_id WHERE status = 'confirmado'")]
    check("group: 5 asados (the planned ones left out)", every["total_asados"] == 5, every["total_asados"])
    check("group: Puntaje total = sum of every confirmed participation",
          abs(every["total_points"] - sum(all_points)) < 1e-9)
    check("group: Puntaje promedio = their mean", abs(every["avg_points"] - sum(all_points) / len(all_points)) < 1e-9)
    check("group: Cocción preferida = Gas, 3", every["coccion"] == ([gas], 3), every["coccion"])
    check("group: Día preferido = Domingo, 2", every["dia"] == (["Domingo"], 2), every["dia"])
    check("group: último asado 2026-08-12, days counted from Chile's today",
          every["last_date"] == D("2026-08-12") and every["days_since_last"] == (today - D("2026-08-12")).days)
    check("group: Mayor racha = 3 days, 7 to 9 March 2026",
          every["streak"] == {"days": 3, "first": D("2026-03-07"), "last": D("2026-03-09"), "ties": 1}, every["streak"])

    a = app_module.build_resumen_kpis(db, ana)
    check("Ana: 3 asados (only the ones she was at)", a["total_asados"] == 3, a["total_asados"])
    check("Ana: Puntaje total = HER points only, not everyone's at her asados",
          abs(a["total_points"] - sum(own_points(ana))) < 1e-9 and a["total_points"] < sum(all_points))
    check("Ana: Cocción = Leña, 2", a["coccion"] == ([lena], 2), a["coccion"])
    check("Ana: a three-way Día tie, listed Monday to Sunday",
          a["dia"] == (["Miércoles", "Sábado", "Domingo"], 1), a["dia"])
    check("Ana: Mayor racha = 2 days (7-8 March)", (a["streak"]["days"], a["streak"]["last"]) == (2, D("2026-03-08")))
    b = app_module.build_resumen_kpis(db, beto)
    check("Beto: último asado is HIS (2026-03-09), not the group's", b["last_date"] == D("2026-03-09"), b["last_date"])
    check("Beto: no two days in a row -> racha 1, three single days tie",
          (b["streak"]["days"], b["streak"]["ties"]) == (1, 3), b["streak"])
    db.close()
    accounts_db.close()

    # --- the page ---
    c = app_module.app.test_client()
    login(c, "kpi_ana", "pw-k")
    flat = lambda url: re.sub(r"\s+", " ", c.get(url).get_data(as_text=True))
    # Just the row of tiles: the Persona form ABOVE it legitimately
    # carries ?year= in a hidden input, so the whole section differs.
    tiles = lambda html: html[html.find('class="stat-tile-row"'):html.find("</section>", html.find('class="stat-tile-row"'))]
    page = flat("/resumen")
    check("/resumen shows the seven tiles", all(t in page for t in (
        ">Asados<", ">Puntaje total<", ">Puntaje promedio<", ">Cocción preferida<", ">Día preferido<",
        ">Días desde el último asado<", ">Mayor racha<")))
    check("...for the whole group by default", "Indicadores del grupo" in page)
    check("...the streak with its dates", "3 días" in page and "07-03 al 09-03-2026" in page)
    check("...a Persona select listing both members", f'<option value="{beto}"' in page and f'<option value="{ana}"' in page)
    beto_page = flat(f"/resumen?persona={beto}")
    check("?persona=<Beto>: the tiles switch to Beto", "Indicadores de Beto" in beto_page
          and f'<option value="{beto}" selected' in beto_page)
    check("?persona=<Beto>: the table's filter form and header links keep persona",
          f'name="persona" value="{beto}"' in beto_page and f"persona={beto}" in beto_page)
    for bad in ("abc", "99999", "-1", "<b>"):
        check(f"?persona={bad!r} -> the whole group, no error", "Indicadores del grupo" in flat(f"/resumen?persona={bad}"))
    check("the tiles IGNORE ?year= (same tiles with and without it)",
          tiles(flat("/resumen?year=2025")) == tiles(page))
    check("...but the table still follows ?year=", flat("/resumen?year=2025") != page)


def run_ranking(app_module, tmp, ids):
    """Resumen's ranking (issues #25 and #14): the leader, the positions
    with shared places on a tie (1, 2, 2, 4), the gap to whoever is ahead,
    movement since the last asado, and the month-by-month replay data. A
    group of its own whose answers are worked out by hand below, so the
    checks compare against numbers decided here."""
    import datetime as dt
    config = settings_as_config()   # the weights live in accounts.db since 3.3.0
    from brasa.commands import groups as manage_groups
    from brasa import asado_record as ar
    from brasa.accounts import connect_existing, create_member_account, find_group_by_slug, group_db_path
    from werkzeug.security import generate_password_hash

    section("19. Resumen ranking (issues #25, #14)")

    # --- a group with known answers ---
    with contextlib.redirect_stdout(io.StringIO()):
        manage_groups.create("grupo-rank", "Grupo Ranking", "rk_ana", "pw-r", "Ana")
    accounts_db = connect_existing("accounts.db")
    db = connect_existing(group_db_path("grupo-rank"))
    db.row_factory = sqlite3.Row
    group = find_group_by_slug(accounts_db, "grupo-rank")
    member = {"Ana": db.execute("SELECT id FROM users WHERE username = 'rk_ana'").fetchone()["id"]}
    for name in ("Beto", "Caro", "Diego"):
        _, member[name] = create_member_account(accounts_db, db, group["id"], f"rk_{name.lower()}",
                                                generate_password_hash("pw"), name, "normal")
    ana, beto, caro, diego = (member[n] for n in ("Ana", "Beto", "Caro", "Diego"))
    actor = ar.Actor(user_id=ana, name="Ana")
    beef = list(config.TIPO_CARNE_WEIGHTS)[0]
    asador, comensal = list(config.ROL_WEIGHTS)[0], list(config.ROL_WEIGHTS)[-1]
    coc, sup, loc = list(config.COCCION_WEIGHTS)[0], list(config.SUPERFICIE_WEIGHTS)[0], list(config.LOCAL_WEIGHTS)[0]

    def make(day, participants, nombre=None):
        return ar.create(db, ar.AsadoInput(date=day, nombre=nombre or f"Rank {day}", tipos_carne=[beef], coccion=coc,
                                           superficie=sup, local=loc, participants=participants), actor, config.puntos)

    # Every asado has the same categories, so an Asador always earns the
    # same p and a Comensal the same q (< p). By hand:
    #   now:    Ana 2p, Beto 2p, Diego p+q, Caro p  -> 1, 1, 3, 4
    #   before the last asado (2 May): Ana 2p, Beto p, Caro p, Diego p -> 1, 2, 2, 2
    make("2026-01-10", [(ana, asador), (beto, asador)])
    make("2026-03-05", [(caro, asador), (diego, asador)])
    make("2026-03-20", [(ana, asador)])
    make("2026-05-02", [(beto, asador), (diego, comensal)], nombre="El último")
    # A planned asado would change everything if it counted (#17).
    make((ar.today() + dt.timedelta(days=30)).isoformat(), [(caro, asador)] * 1)
    points = lambda who, rol: db.execute(
        "SELECT points FROM participations WHERE user_id = ? AND rol = ? LIMIT 1", (who, rol)).fetchone()[0]
    p, q = points(ana, asador), points(diego, comensal)
    check("(setup) a Comensal earns less than an Asador", q < p, (p, q))

    from brasa.standings import Period, ALL_TIME
    r = app_module.build_ranking(db, ALL_TIME)
    names = [e["name"] for e in r["entries"]]
    check("order: points, then name on a tie (Ana, Beto, Diego, Caro)", names == ["Ana", "Beto", "Diego", "Caro"], names)
    check("places are shared on a tie: 1, 1, 3, 4", [e["rank"] for e in r["entries"]] == [1, 1, 3, 4])
    check("two leaders (a tie for 1st), Diego right behind",
          [e["name"] for e in r["leaders"]] == ["Ana", "Beto"] and [e["name"] for e in r["runner_up"]] == ["Diego"])
    check("lead margin = 2p - (p+q)", r["lead_margin"] == round(2 * p - (p + q), 2), r["lead_margin"])
    by = {e["name"]: e for e in r["entries"]}
    check("points are the sum of each person's confirmed participations (planned left out)",
          by["Caro"]["points"] == round(p, 2) and by["Ana"]["points"] == round(2 * p, 2))
    check("Diego is 'a p-q pts de Beto' (the nearest person with more points)",
          (by["Diego"]["ahead"], by["Diego"]["gap"]) == ("Beto", round(p - q, 2)), (by["Diego"]["ahead"], by["Diego"]["gap"]))
    check("Caro is 'a q pts de Diego'", (by["Caro"]["ahead"], by["Caro"]["gap"]) == ("Diego", round(q, 2)))
    check("asados and 'de asador' counts", (by["Beto"]["asados"], by["Beto"]["asador"], by["Diego"]["asador"]) == (2, 2, 1))
    check("movement since the last asado: Ana 0, Beto +1, Diego -1, Caro -2",
          [by[n]["move"] for n in ("Ana", "Beto", "Diego", "Caro")] == [0, 1, -1, -2],
          [by[n]["move"] for n in ("Ana", "Beto", "Diego", "Caro")])
    check("the last asado is named", r["last_asado"]["nombre"] == "El último")
    race = r["race"]
    check("replay: one frame per month, January to May, empty months included",
          race["labels"] == ["ene 2026", "feb 2026", "mar 2026", "abr 2026", "may 2026"], race["labels"])
    check("replay: January = Ana p, Beto p, the others 0 (in final order)",
          race["frames"][0] == [round(p, 2), round(p, 2), 0, 0], race["frames"][0])
    check("replay: the last frame IS the final standings",
          race["frames"][-1] == [e["points"] for e in r["entries"]])

    one = app_module.build_ranking(db, Period(start=dt.date(2026, 1, 10), end=dt.date(2026, 1, 10)))
    check("a single asado: no movement shown (nobody is 'nuevo' when everyone would be)",
          all(e["move"] is None for e in one["entries"]))
    check("a single asado: no runner-up, no margin", one["runner_up"] == [] and one["lead_margin"] is None)
    two = app_module.build_ranking(db, Period(start=dt.date(2026, 3, 1)))
    check("someone whose first asado in the period is the last one is 'nuevo'",
          {e["name"]: e["move"] for e in two["entries"]}["Beto"] == "nuevo")
    check("no rows -> None", app_module.build_ranking(db, Period(start=dt.date(2100, 1, 1))) is None)
    db.close()
    accounts_db.close()

    # --- the page ---
    c = app_module.app.test_client()
    login(c, "rk_ana", "pw-r")
    flat = lambda url: re.sub(r"\s+", " ", c.get(url).get_data(as_text=True))
    page = flat("/resumen")
    check("/resumen leads with the leader section (Líderes, both names)",
          'class="ranking-leader"' in page and "Líderes" in page and "empate" in page
          and page.find('class="ranking-leader"') < page.find('class="ranking"'))
    check("podium medals carry their place in words", 'aria-label="1er lugar"' in page and 'aria-label="3er lugar"' in page)
    check("...and 4th place gets no medal", page.count("medal medal-none") == 1, page.count("medal medal-none"))
    check("movement reads as words, not colour: 'sube 1', 'baja 2'", "sube 1" in page and "baja 2" in page)
    check("the replay controls are there, hidden until the script shows them",
          'id="ranking-player" hidden' in page and "Ver la temporada" in page)
    check("the old Plotly line chart is gone", "plotly" not in page.lower())
    check("the full table is folded by default...", '<details class="ranking-table" id="tabla">' in page)
    sorted_page = flat("/resumen?sort=participaciones&dir=desc")
    check("...and open right after sorting it", '<details class="ranking-table" id="tabla" open>' in sorted_page)
    check("sort links land on the table (#tabla)", "#tabla" in page)
    check("?semester=2 (nothing then): ranking and table both empty",
          "Ninguna participación coincide" in flat("/resumen?semester=2")
          and 'class="ranking-leader"' not in flat("/resumen?semester=2")
          and 'id="tabla"' not in flat("/resumen?semester=2"))
    jan = flat("/resumen?year=2026&semester=1")
    check("the leader section names the period", "2026, 1° (ene–jun)" in jan)


def run_standings(app_module, tmp, ids):
    """standings.py (issue #14): the ONE place "who's ahead" is decided.
    A tiny in-memory group whose answers are obvious by eye, then every
    page that shows standings is checked to agree with it."""
    import datetime as dt
    from brasa import standings
    from brasa import profiles
    from brasa.standings import Period, ALL_TIME

    section("19b. standings: one rule for every page (issue #14)")

    # --- the pure rules ---
    check("ranks(): a tie shares the place and skips the next", standings.ranks([50, 40, 40, 30]) == [1, 2, 2, 4])
    check("ranks(): float noise doesn't split a tie", standings.ranks([33.000000000000004, 33.0]) == [1, 1])
    check("ranks([]) -> []", standings.ranks([]) == [])
    pts = {1: 5.0, 2: 8.0, 3: 8.0, 4: 2.0}
    check("place(): 1 + how many have more (8, 8 -> 1st; 5 -> 3rd)",
          [standings.place(pts, m) for m in (2, 3, 1, 4)] == [1, 1, 3, 4])
    check("place() of someone with no points is None", standings.place(pts, 99) is None)

    # --- a tiny group: three people level on points, one behind ---
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.execute("CREATE TABLE asados (id INTEGER PRIMARY KEY, nombre TEXT, date TEXT, status TEXT)")
    mem.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    mem.execute("CREATE TABLE participations (id INTEGER PRIMARY KEY, user_id INTEGER, asado_id INTEGER, points REAL, rol TEXT)")
    # Names chosen so a plain sort ("Ana", "Zoe", "ana", "beto") would be
    # wrong: ignoring capitals the two Anas come first, the older member
    # (lower id) before the newer one.
    mem.executemany("INSERT INTO users VALUES (?, ?)", [(1, "beto"), (2, "ana"), (3, "Ana"), (4, "Zoe")])
    mem.executemany("INSERT INTO asados VALUES (?, ?, ?, ?)", [
        (1, "Enero", "2026-01-10", "confirmado"),
        (2, "Julio", "2026-07-10", "confirmado"),
        (3, "Futuro", "2099-01-01", "planificado"),
    ])
    mem.executemany("INSERT INTO participations (user_id, asado_id, points, rol) VALUES (?, ?, ?, ?)", [
        # 0.1 + 0.2 is 0.30000000000000004 as floats: must tie with 0.3.
        (1, 1, 0.1, "Asador"), (1, 2, 0.2, "Comensal"),
        (2, 1, 0.3, "Comensal"),
        (3, 2, 0.3, "Asador"),
        (4, 1, 0.25, "Comensal"),
        (4, 3, 9.0, "Asador"),      # planned: must never count
    ])
    table = standings.totals(mem)
    check("listing: points first, ties alphabetical ignoring capitals, then older member first",
          [e["user_id"] for e in table] == [2, 3, 1, 4], [(e["name"], e["points"]) for e in table])
    check("three-way tie at 0.3 (float noise rounded away), Zoe 4th",
          [e["rank"] for e in table] == [1, 1, 1, 4] and table[2]["points"] == 0.3, [e["rank"] for e in table])
    check("a planned asado counts for nothing (Zoe 0.25, 1 asado)",
          (table[3]["points"], table[3]["asados"]) == (0.25, 1))
    check("'a cargo del fuego' is config.FIRE_ROLE", {e["user_id"]: e["fire"] for e in table} == {1: 1, 2: 0, 3: 1, 4: 0})

    # --- periods ---
    names = lambda period: [e["name"] for e in standings.totals(mem, period)]
    check("Period(semester='1'): January only", names(Period(semester="1")) == ["ana", "Zoe", "beto"])
    check("Period(semester='2'): July only", names(Period(semester="2")) == ["Ana", "beto"])
    check("Period(year=...) matches the calendar year", names(Period(year="2025")) == [] and len(names(Period(year="2026"))) == 4)
    check("Period(start=, end=) is inclusive on both ends",
          names(Period(start=dt.date(2026, 7, 10), end=dt.date(2026, 7, 10))) == ["Ana", "beto"])
    check("a hostile year is only ever a parameter (no rows, no error)",
          names(Period(year="2026' OR '1'='1")) == [])
    check("every Period carries the confirmed-only condition",
          all("confirmado" in Period(**kw).where()[0] for kw in ({}, {"year": "2026"}, {"start": dt.date(2026, 1, 1)})))

    # --- every page agrees ---
    summary = app_module.build_group_summary(mem)["participants"]
    ranking = app_module.build_ranking(mem, ALL_TIME)["entries"]
    check("home strip lists people in exactly Resumen's ranking order",
          [p["user_id"] for p in summary] == [e["user_id"] for e in ranking] == [2, 3, 1, 4])
    check("home strip shows the rounded totals (0.3, not 0.30000000000000004)", summary[2]["points"] == 0.3)
    stats = profiles.group_stats(mem, dt.date(2026, 12, 17))
    check("the profile's Posición equals the ranking's place for everyone",
          all(profiles.position(stats, e["user_id"]) == e["rank"] for e in ranking))
    from brasa import wrapped
    w = wrapped.ranking([dict(r) for r in standings.load(mem, Period(start=dt.date(2026, 1, 1), end=dt.date(2026, 12, 31)))])
    check("the Wrapped ranks a period the same way", [(e["user_id"], e["rank"]) for e in w] == [(e["user_id"], e["rank"]) for e in ranking])
    mem.close()


def run_formatting(app_module, tmp, ids):
    """formatting.py: the one place numbers, dates and month names are
    written for the group (it replaced seven month tables and two
    fmt_num copies)."""
    import datetime as dt
    from brasa import formatting as f

    section("19c. formatting: Spanish months, decimal commas")
    d = dt.date(2026, 3, 14)
    check("month_name: full and short, lowercase", (f.month_name(3), f.month_name(12, short=True)) == ("marzo", "dic"))
    check("twelve months, each with a 3-letter short name that starts it",
          len(f.MONTHS) == len(f.MONTHS_SHORT) == 12
          and all(full.startswith(short) for full, short in zip(f.MONTHS, f.MONTHS_SHORT)))
    check("day_month / short_day / month_year",
          (f.day_month(d), f.short_day(d), f.month_year(d), f.month_year(d, short=True))
          == ("14 de marzo", "14 mar", "marzo 2026", "mar 2026"))
    check("number(): thousands with '.', decimals with ',' (1.234,5; 42; 1.000.000)",
          (f.number(1234.5, 1), f.number(42), f.number(1e6), f.number(None)) == ("1.234,5", "42", "1.000.000", "0"))
    check("compact(): at most one decimal, no ',0' (4; 3,5)", (f.compact(4.0), f.compact(3.5), f.compact(0.04)) == ("4", "3,5", "0"))
    check("points(): always one decimal (11,4; 0,0)", (f.points(11.4), f.points(None), f.points(3)) == ("11,4", "0,0", "3,0"))
    check("initials(): first letters of two words", (f.initials("Don Nicola"), f.initials("checo"), f.initials("")) == ("DN", "C", "?"))
    check("a title capitalises with .capitalize() (Marzo)", f.month_name(3).capitalize() == "Marzo")


def run_migrations(app_module, tmp, ids):
    """The migration runner (migrations/__init__.py) and manage.py, the
    one command a deploy types. Works on COPIES of this run's test
    groups, shaped like old databases by undoing a migration by hand."""
    import shutil
    import migrations
    import manage
    from migrations.engine import count_all_tables, index_exists, table_exists
    from brasa.accounts import ACCOUNTS_DATABASE, group_db_path

    section("21. migrations: one runner, one command (manage.py)")
    found = migrations.discover()
    numbers = [n for n, _ in found]
    check("migrations are numbered 1..N with no gap or repeat", numbers == list(range(1, len(numbers) + 1)), numbers)
    check("every migration says what it is, where it runs, and has main()",
          all(m.NAME and m.TARGET in ("groups", "accounts") and callable(m.main) for _, m in found))
    check("find() by number and by name", migrations.find("5") is migrations.find("005") is migrations.find("add_fotos"))

    # An old-shaped copy: no photo table, no unique index on place names.
    old = str(Path(tmp, "old-shape.db"))
    shutil.copy(group_db_path("grupo-a"), old)
    db = sqlite3.connect(old)
    db.executescript("""DROP INDEX IF EXISTS idx_asado_fotos_asado_id;
                        DROP INDEX IF EXISTS idx_asado_fotos_added_by;
                        DROP TABLE asado_fotos;
                        DROP INDEX IF EXISTS idx_locations_name_unique;""")
    db.commit()
    rows_before = count_all_tables(db)
    db.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc = migrations.run_all(accounts_path=ACCOUNTS_DATABASE, group_paths=[old])
    db = sqlite3.connect(old)
    rebuilt = table_exists(db, "asado_fotos") and index_exists(db, "idx_asado_fotos_asado_id")
    rows_after = {t: n for t, n in count_all_tables(db).items() if t in rows_before}
    db.close()
    check("run_all() brings an old-shaped copy up to date (photos table, its indexes)", rc == 0 and rebuilt, quiet.getvalue()[-400:])
    check("... without changing a single row count", rows_before == rows_after)
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc2 = migrations.run_all(accounts_path=ACCOUNTS_DATABASE, group_paths=[old])
    check("a second run changes nothing and says so", rc2 == 0 and "ALREADY present" in quiet.getvalue()
          and "CREATED" not in quiet.getvalue())

    # A run STOPS at the first failure: duplicate place names make 003
    # refuse, so 005 (photos) must not run after it.
    stop = str(Path(tmp, "stop.db"))
    shutil.copy(group_db_path("grupo-a"), stop)
    db = sqlite3.connect(stop)
    # Rebuild locations WITHOUT its UNIQUE name (the shape groups created
    # between 2.0 and 2.0.1 had - a column constraint can't be dropped,
    # only rebuilt), then drop the photos table 005 would create.
    db.executescript("""DROP INDEX IF EXISTS idx_asado_fotos_asado_id;
                        DROP INDEX IF EXISTS idx_asado_fotos_added_by;
                        DROP TABLE asado_fotos;
                        CREATE TABLE locations_old_shape (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            name TEXT NOT NULL, address TEXT NOT NULL,
                            latitude REAL NOT NULL, longitude REAL NOT NULL,
                            created_by INTEGER, created_at TEXT NOT NULL,
                            FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL);
                        INSERT INTO locations_old_shape SELECT id, name, address, latitude, longitude, created_by, created_at FROM locations;
                        DROP TABLE locations;
                        ALTER TABLE locations_old_shape RENAME TO locations;
                        CREATE INDEX idx_locations_created_by ON locations (created_by);""")
    db.execute("INSERT INTO locations (name, address, latitude, longitude, created_at) VALUES ('Dup', 'a', 1, 1, '2026-01-01')")
    db.execute("INSERT INTO locations (name, address, latitude, longitude, created_at) VALUES ('Dup', 'b', 2, 2, '2026-01-01')")
    db.commit()
    db.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc3 = migrations.run_all(accounts_path=ACCOUNTS_DATABASE, group_paths=[stop])
    db = sqlite3.connect(stop)
    photos_after = table_exists(db, "asado_fotos")
    db.close()
    check("duplicate place names: 003 refuses, the run STOPS (005 never ran)",
          rc3 == 1 and "'Dup' x2" in quiet.getvalue() and "STOPPED at migration 003" in quiet.getvalue()
          and not photos_after, quiet.getvalue()[-300:])

    # --- manage.py: the command line itself ---
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        listed = manage.main(["migrate", "--list"])
    check("`manage.py migrate --list` lists every migration in order",
          listed == 0 and quiet.getvalue().count("\n") == len(found) and quiet.getvalue().startswith("001"))
    with contextlib.redirect_stdout(io.StringIO()):
        unknown = manage.main(["migrate", "--only", "999"])
        paths_alone = manage.main(["migrate", old])
        one = manage.main(["migrate", "--only", "5", old])
    check("`--only 999` is an error; paths without --only are refused; --only 5 on a copy works",
          (unknown, paths_alone, one) == (1, 1, 0))
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            manage.main(["create-user", "grupo-a", "x", "y", "Z", "superadmin"])
            bad_role = None
        except SystemExit as e:
            bad_role = e.code
    check("manage.py rejects a role that isn't normal/admin before touching anything", bad_role == 2)
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        made = manage.main(["create-user", "grupo-a", "cli_user", "pw-cli", "Desde Terminal"])
    check("`manage.py create-user` adds a login to a group", made == 0, quiet.getvalue())
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        listed_groups = manage.main(["groups"])
    check("`manage.py groups` lists the groups and the staff",
          listed_groups == 0 and "grupo-a" in quiet.getvalue() and "Staff" in quiet.getvalue())


def main():
    parser = argparse.ArgumentParser(description="Smoke-test the asados app against throwaway data.")
    parser.add_argument("--real-copy", action="store_true", help="also browse every page against a COPY of the real data")
    parser.add_argument("--browser", action="store_true", help="also run the Playwright layout sweep")
    parser.add_argument("--all", action="store_true", help="everything")
    parser.add_argument("--keep", action="store_true", help="don't delete the temp folder afterwards")
    args = parser.parse_args()
    if args.all:
        args.real_copy = args.browser = True

    before = fingerprint(real_data_files())
    original_cwd = os.getcwd()
    tmp = tempfile.mkdtemp(prefix="asados-smoke-")
    print(f"Throwaway site: {tmp}")
    os.chdir(tmp)  # point 1 of the header - BEFORE any project import
    crashed = False
    try:
        sys.path.insert(0, str(REPO_ROOT))
        section("setup")
        ids = build_throwaway_site()
        app_module = import_app(tmp)
        run_functional(app_module, tmp, ids)
        run_record_module(app_module, tmp, ids)
        run_planned(app_module, tmp, ids)
        run_calendar(app_module, tmp, ids)
        run_brand(app_module, tmp, ids)
        run_fotos(app_module, tmp, ids)
        run_calculadora(app_module, tmp, ids)
        run_backoffice(app_module, tmp, ids)
        run_wrapped(app_module, tmp, ids)
        run_kpis(app_module, tmp, ids)
        run_ranking(app_module, tmp, ids)
        run_standings(app_module, tmp, ids)
        run_formatting(app_module, tmp, ids)
        run_migrations(app_module, tmp, ids)
        run_profile(app_module, tmp, ids)
        run_backoffice_perfil(app_module, tmp, ids)
        if args.browser:
            run_browser(app_module, tmp)
            run_wrapped_browser(app_module, tmp)
        if args.real_copy:
            run_real_copy(app_module, tmp)
    except Exception:
        crashed = True
        traceback.print_exc()
        check("the smoke test itself ran to completion", False, "crashed - see traceback above")
    finally:
        os.chdir(original_cwd)

    section("safety: real data untouched")
    after = fingerprint(real_data_files())
    check(f"{len(before)} real database file(s) byte-identical before and after", before == after,
          "A REAL DATABASE CHANGED DURING THE TEST - check backups/ before doing anything else")

    if args.keep or crashed:
        print(f"\nKept the throwaway folder: {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)

    fails = [r for r in RESULTS if r[0] == "FAIL"]
    notes = [r for r in RESULTS if r[0] == "NOTE"]
    passes = sum(1 for r in RESULTS if r[0] == "PASS")
    print("\n" + "=" * 64)
    print(f"{passes} passed, {len(fails)} failed, {len(notes)} note(s)")
    for status, sec, name, detail in fails:
        print(f"  FAIL [{sec}] {name}" + (f"\n       -> {detail}" if detail else ""))
    print("SMOKE TEST " + ("FAILED" if fails else "PASSED"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
