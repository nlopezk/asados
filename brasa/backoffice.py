# =====================================================================
# backoffice.py
# The BACKOFFICE: a separate, staff-only "site" inside the app, at
# /backoffice, where the site-wide scoring settings are changed (and,
# in later steps, the beef cuts and the Calculadora's parameters).
#
# WHO GETS IN: accounts with the STAFF flag (accounts.is_staff), which
# is only ever switched on from the terminal:
#     python manage.py staff <username> on
# Everyone else - logged in or not - gets a plain 404 "not found" for
# every /backoffice address, rather than a "forbidden" or a login
# redirect: the address shouldn't even admit that it exists. Staff log
# in through the normal /login page; a staff account with no group goes
# straight here (see login() in app.py), one with a group finds a link
# on its Configuración page.
#
# WHY A BLUEPRINT: Flask's way of grouping routes under one address
# prefix (/backoffice/...) with their own templates folder
# (templates/backoffice/). Everything else in the app is still one flat
# app.py; the backoffice is the one part meant to feel like a different
# site, so it gets its own file.
#
# IT NEVER IMPORTS app.py: app.py imports THIS file, and the two
# importing each other would be a circular import. The one thing it
# needs from app.py - the accounts.db connection for this request - is
# handed over by app.py calling configurar() at start-up.
#
# CSRF: app.py's before_request check covers every POST in the whole
# app, blueprints included, so these forms carry the same hidden
# csrf_token input as every other form.
#
# THE TWO-STEP SAVE: every change goes Revisar (a page showing old ->
# new, nothing written) -> Confirmar (written, logged). See ajustes.py,
# the note above Cambio, for why the save works the changes out again
# instead of trusting the confirmation page.
# =====================================================================

import functools

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from brasa import ajustes
from brasa import ajustes_perfil
from brasa.config import FORMULA, VARIABLE_LABELS

bp = Blueprint("backoffice", __name__, url_prefix="/backoffice")

# Filled by configurar(): app.py's get_accounts_db (one connection per
# request, closed by app.py's teardown).
_get_accounts_db = None


def configurar(get_accounts_db):
    """Called once by app.py, before registering the blueprint."""
    global _get_accounts_db
    _get_accounts_db = get_accounts_db


def staff_required(view_function):
    """
    Lets a request through only if it comes from a STAFF account
    (g.staff, set by app.py's load_logged_in_user()). Anyone else gets
    404 - see the header for why not 403 or a login redirect. Every
    route in this file uses it; a route without it would be a hole.
    """
    @functools.wraps(view_function)
    def wrapped_view(*args, **kwargs):
        if not g.get("staff"):
            abort(404)
        return view_function(*args, **kwargs)
    return wrapped_view


# Every template here gets the formula's variable labels and the weight
# formatter without each route passing them.
@bp.context_processor
def inject_backoffice_helpers():
    return {"variable_labels": VARIABLE_LABELS, "fmt_peso": ajustes.fmt_peso}


@bp.route("/")
@staff_required
def inicio():
    """The backoffice's front door: Puntos is the first (and, for now,
    main) section."""
    return redirect(url_for("backoffice.puntos"))


@bp.route("/puntos")
@staff_required
def puntos():
    """Every option of every scored variable, with its weight: one table
    (and one "Revisar cambios" form) per variable, plus a small "add an
    option" form under each."""
    datos = ajustes.cargar_puntos(_get_accounts_db())
    return render_template(
        "backoffice/puntos.html",
        secciones=[(v, datos.de(v)) for v in ajustes.VARIABLES],
        formula=FORMULA,
        peso_maximo=ajustes.PESO_MAXIMO,
        success=request.args.get("success"),
        error=request.args.get("error"),
    )


def _campos_del_formulario():
    """The submitted form as (name, value) pairs, minus the CSRF token
    (the confirmation page adds its own fresh one). The confirmation page
    re-submits exactly these as hidden inputs, so "Confirmar" saves the
    very same proposal that was reviewed."""
    return [(k, v) for k, v in request.form.items(multi=True) if k != "csrf_token"]


@bp.route("/puntos/revisar", methods=["POST"])
@staff_required
def revisar_puntos():
    """Step 1 of a change: show what WOULD change, old -> new. Writes
    nothing."""
    try:
        cambios = ajustes.revisar(ajustes.cargar_puntos(_get_accounts_db()), request.form)
    except ajustes.AjusteInvalido as e:
        return redirect(url_for("backoffice.puntos", error=str(e)))
    if not cambios:
        return redirect(url_for("backoffice.puntos", success="No había nada distinto que guardar."))
    return render_template(
        "backoffice/confirmar.html",
        cambios=cambios,
        campos=_campos_del_formulario(),
        guardar_url=url_for("backoffice.guardar_puntos"),
        volver_url=url_for("backoffice.puntos"),
        # Planned asados re-freeze their weights when they're next saved
        # (which is also how they get confirmed). Only weight changes
        # make that worth saying.
        cambia_pesos=any(c.campo in ("Peso", "Nueva categoría") for c in cambios),
    )


@bp.route("/puntos/guardar", methods=["POST"])
@staff_required
def guardar_puntos():
    """Step 2: write it (ajustes.guardar works it out again first)."""
    try:
        cambios = ajustes.guardar(_get_accounts_db(), request.form,
                                  g.staff["account_id"], g.staff["username"])
    except ajustes.AjusteInvalido as e:
        return redirect(url_for("backoffice.puntos", error=str(e)))
    if not cambios:
        return redirect(url_for("backoffice.puntos", success="No había nada distinto que guardar."))
    n = len(cambios)
    return redirect(url_for("backoffice.puntos",
                            success=f"Guardado: {n} cambio{'s' if n != 1 else ''}. Ya rige en todos los grupos."))


# ---------------------------------------------------------------------
# PERFIL: the levels ("El camino del fuego") and the badges
# ---------------------------------------------------------------------
# Same two steps as Puntos (revisar -> confirmar), same log. The rules
# live in ajustes_perfil.py; these routes only show and redirect.
#
# ONE DIFFERENCE worth knowing: levels and badges are COMPUTED on every
# profile visit (nothing about them is stored per person), so a change
# here applies to everyone's past at once - lower "Parrillero" to 20
# points and whoever has 22 is a Parrillero on their next visit. Points
# themselves never change. The confirmation page says so.
@bp.route("/perfil")
@staff_required
def perfil():
    """The levels and the badges, each in its own editable table."""
    db = _get_accounts_db()
    return render_template(
        "backoffice/perfil.html",
        niveles=ajustes_perfil.cargar_niveles(db),
        insignias=ajustes_perfil.cargar_insignias(db),
        tipos=ajustes_perfil.TIPOS,
        medallas=ajustes_perfil.MEDALLAS,
        iconos=ajustes_perfil.ICONOS,
        fmt_desde=ajustes_perfil.fmt_desde,
        niveles_maximos=ajustes_perfil.NIVELES_MAXIMOS,
        success=request.args.get("success"),
        error=request.args.get("error"),
    )


@bp.route("/perfil/revisar", methods=["POST"])
@staff_required
def revisar_perfil():
    """Step 1: what WOULD change. Writes nothing."""
    try:
        cambios = ajustes_perfil.revisar(_get_accounts_db(), request.form)
    except ajustes_perfil.AjusteInvalido as e:
        return redirect(url_for("backoffice.perfil", error=str(e)))
    if not cambios:
        return redirect(url_for("backoffice.perfil", success="No había nada distinto que guardar."))
    return render_template(
        "backoffice/confirmar.html",
        cambios=cambios,
        campos=_campos_del_formulario(),
        guardar_url=url_for("backoffice.guardar_perfil"),
        volver_url=url_for("backoffice.perfil"),
        es_perfil=True,
    )


@bp.route("/perfil/guardar", methods=["POST"])
@staff_required
def guardar_perfil():
    """Step 2: write it (worked out again against the database first)."""
    try:
        cambios = ajustes_perfil.guardar(_get_accounts_db(), request.form,
                                         g.staff["account_id"], g.staff["username"])
    except ajustes_perfil.AjusteInvalido as e:
        return redirect(url_for("backoffice.perfil", error=str(e)))
    if not cambios:
        return redirect(url_for("backoffice.perfil", success="No había nada distinto que guardar."))
    n = len(cambios)
    return redirect(url_for("backoffice.perfil",
                            success=f"Guardado: {n} cambio{'s' if n != 1 else ''}. Ya se ve en todos los perfiles."))


@bp.route("/registro")
@staff_required
def registro():
    """Every change made in the backoffice, newest first."""
    return render_template("backoffice/registro.html",
                           filas=ajustes.registro(_get_accounts_db()))
