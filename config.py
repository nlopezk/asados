# =====================================================================
# config.py
# The points FORMULA, and the descriptive cut list.
#
# WHAT USED TO BE HERE AND ISN'T ANY MORE (Dec 2026): the WEIGHTS - how
# much "Gas", "Disco" or "Comensal" is worth (TIPO_CARNE_WEIGHTS,
# COCCION_WEIGHTS, SUPERFICIE_WEIGHTS, LOCAL_WEIGHTS, ROL_WEIGHTS), plus
# which Tipo de Carne opens the cut picker and each one's emoji. They
# moved to the database (accounts.db's `categorias` table), and staff
# change them from the backoffice at /backoffice. ajustes.py reads them.
# Editing numbers here would do nothing, which is exactly why they were
# removed rather than kept as a second copy. The values they had on the
# day of the move are recorded in migrate_add_backoffice.py.
#
# WHY THE FORMULA STAYED: it's evaluated with eval() (see
# evaluate_formula() below), and that is only safe because a developer
# writes it here, in code. A formula typed into a web page would be
# code typed into a web page. See
# docs/adr/0004-scoring-settings-live-in-the-database.md.
#
# THE FORMULA IS WRITTEN BELOW AS ACTUAL TEXT (see FORMULA), using the
# 5 variable names: carne, coccion, superficie, local, rol. You can
# rewrite it into ANY algebraic shape you want — different groupings,
# different coefficients, extra terms — and that single line is the
# ONLY thing you ever need to change. Both the real calculation AND
# the live on-screen preview read from this exact same string, so they
# can never disagree with each other.
#
# Example shapes you could paste in here later:
#   "(0.6 * carne + 0.4 * coccion) * superficie * local * rol"
#   "carne + (0.4 * coccion + 0.3 * superficie) * local * rol"
# =====================================================================

FORMULA = "(0.6 * carne + 0.4 * coccion) * superficie * local * rol"

# Human-readable label for each variable used in FORMULA. Used ONLY for
# display (the live preview on the "New Asado" page shows the formula
# using these names instead of the raw variable names above). Keeping
# this here too means renaming a label is also a single, one-place edit.
VARIABLE_LABELS = {
    "carne": "Tipo Carne",
    "coccion": "Tipo Cocción",
    "superficie": "Superficie",
    "local": "Local",
    "rol": "Rol",
}

# =====================================================================
# NON-SCORING DATA BELOW THIS LINE
# =====================================================================
# Everything from here down is DESCRIPTIVE ONLY. Unlike the weights
# (now in the database, see the header), none of it has a number, none
# of it is read by FORMULA or evaluate_formula(), and none of it can
# change anyone's points — not now, and not by accident
# later. Adding fifty cuts to CORTES_VACUNO below leaves every stored
# `points` value in the database byte-identical.
#
# This is the same separation schema.sql makes physically: the
# asado_cortes table deliberately has NO `corte_weight` column, where
# asado_tipo_carne has one. Two files, one rule — if you ever find
# yourself wanting to give a corte a number, that's a deliberate new
# decision with its own migration, not something to slip in here.
# =====================================================================

# Every individual beef cut.
#   key   = the cut's display name, exactly as it is STORED in
#           asado_cortes.corte and shown on screen (the full text, not
#           a slug -- same convention as asado_tipo_carne.tipo_carne).
#   value = the id of the matching region in the cow drawing
#           (vaca_svg.svg), or None for a cut with no drawn region.
#
# THE SLUGS ARE THE DRAWING'S OWN ELEMENT IDS, COPIED VERBATIM. That is
# deliberate: the SVG is hand-drawn in Inkscape, and matching it exactly
# means the artwork can be reopened, edited and re-exported without
# anyone having to remember a renaming step in between. A prettier slug
# here would be one more thing to keep in sync, and a mismatch fails
# SILENTLY -- the region simply never lights up, with nothing in the
# console to say why. check_cow_svg.py exists to catch exactly that.
#
# Two consequences of "verbatim" worth knowing before you tidy them:
#   * The ids are Title_Case here and were lowercase before 1.7.3. They
#     changed because the DRAWING changed, not for any reason in this
#     file. Don't normalise them.
#   * "Entra__a" is Entrana with the enye mangled: Inkscape sanitises
#     non-ASCII out of object ids, and the two-byte UTF-8 enye became
#     two underscores. Ugly, but stable and correct. Renaming that one
#     object in Inkscape to a plain ASCII "Entrana" and updating this
#     line would be a fine tidy-up; changing it HERE alone would break
#     the region.
#
# ONE cut currently has no region: Coludas. It had one until 1.7.3,
# when the redraw dropped it. It stays fully selectable from the
# dropdown -- the dropdown is the complete list, the diagram is a
# visual shortcut into it -- and it is deliberately NOT deleted:
# asado_cortes stores the display name as text, so anything already
# recorded as "Coludas" on the live site keeps showing correctly, and
# stays re-pickable. Draw it again and swap the None for the new id;
# that is the whole change (see CLAUDE.md).
#
# Names are CHILEAN, and that is not incidental. This group's own 239
# asado titles are full of Punta de Ganso, Lomo Vetado, Punta Picana,
# Malaya, Plateada, Tapabarriga, Sobrecostilla, Palanca and Abastero --
# not Argentine "Bife de Chorizo", not US "Ribeye"/"Brisket". If you
# extend this list, stay in that vocabulary; a well-meaning swap to a
# US or Argentine cut chart would be wrong for these users.
#
# The order here is ANATOMICAL, front to back, with section comments
# matching the groupings a butcher's chart uses -- which is what makes
# this list readable side by side with the drawing when you're checking
# that every region has a home.
#
# It is NOT the order anyone sees. The picker and the reference page
# both sort alphabetically (app.py's cortes_alfabeticos()), because
# anatomical order is useless for finding a cut whose name you already
# know. Storage order and display order are deliberately different; if
# you reorder this list, nothing on screen moves.
CORTES_VACUNO = {
    # --- Cuarto delantero: cuello, paleta, pecho ---
    "Charchas":           "Charchas",
    "Cogote":             "Cogote",
    "Huachalomo":         "Huachalomo",
    "Asado Carnicero":    "Asado_Carnicero",
    "Tapapecho":          "Tapapecho",
    "Punta Paleta":       "Punta_Paleta",
    "Posta Paleta":       "Posta_Paleta",
    "Choclillo":          "Choclillo",
    "Lagarto de Mano":    "Lagarto",
    # --- Lomo (la linea del espinazo) ---
    "Lomo Vetado":        "Lomo_Vetado",
    "Lomo Liso":          "Lomo_Liso",
    "Filete":             "Filete",
    # --- Costillar y falda ---
    "Sobrecostilla":      "Sobrecostilla",
    "Asado de Tira":      "Asado_Tira",
    "Plateada":           "Plateada",
    "Malaya":             "Malaya",
    "Estomaguillo":       "Estomaguillo",
    "Pollo Barriga":      "Pollo_Barriga",
    "Tapabarriga":        "Tapabarriga",
    "Entraña":       "Entra__a",
    "Palanca":            "Palanca",
    # --- Cuarto trasero: pierna y cadera ---
    "Punta Picana":       "Punta_Picana",
    "Asiento":            "Asiento",
    "Ganso":              "Ganso",
    "Punta de Ganso":     "Punta_Ganso",
    "Pollo Ganso":        "Pollo_Ganso",
    "Posta Rosada":       "Posta_Rosada",
    "Posta Negra":        "Posta_Negra",
    "Abastero":           "Abastero",
    # --- Patas ---
    "Osobuco de Mano":    "Osobuco_Mano",
    "Osobuco de Pierna":  "Osobuco_pierna",
    # --- Sin region en el diagrama (ver el comentario de arriba) ---
    "Coludas":            None,
}

# ---------------------------------------------------------------------
# PROFILE (issue #34)
# ---------------------------------------------------------------------
# The profile's LEVELS and BADGES used to be here and in badges.py.
# Since Dec 2026 they live in accounts.db and staff edit them from the
# backoffice (/backoffice/perfil; ajustes_perfil.py). What stays here is
# the one RULE they share with the rest of the app:
#
# The Rol that counts as "a cargo del fuego" (in charge of the fire) on
# the profile: the right-hand column of the points band and the badges
# "Primer fuego" and "Mano firme". Only the Asador: the Co-parrillero
# helps, but isn't the one running the grill. Must be the exact name
# of a Rol category (backoffice -> Puntos; accounts.db since 3.3.0).
FIRE_ROLE = "Asador"


def evaluate_formula(variables):
    """
    Puts five WEIGHTS through FORMULA and returns the points, rounded to
    2 decimals. `variables` is {"carne": ..., "coccion": ..., "superficie":
    ..., "local": ..., "rol": ...} - numbers, already looked up by
    ajustes.Puntos.calcular_puntos(), which is what the rest of the app
    calls (saving an asado and the live preview alike). THIS IS THE ONLY
    PLACE THE FORMULA IS CALCULATED.

    eval() runs a STRING as if it were real Python code. We give it a
    small "variables" dictionary as its only vocabulary — it can ONLY
    see carne/coccion/superficie/local/rol and basic math operators
    (+, -, *, /, parentheses), nothing else. The empty "__builtins__"
    blocks access to anything dangerous (like file access) as an
    extra safety habit — though note this is safe here specifically
    because FORMULA is a line YOU write in your own source code, never
    something typed by a website visitor. eval() would be dangerous
    if it ran text submitted through a web form; it's not dangerous
    here because the text only ever comes from this file. That is the
    reason the backoffice can change the weights but not the formula.
    """
    points = eval(FORMULA, {"__builtins__": {}}, dict(variables))
    # round() to 2 decimals just for a cleaner number to display/store.
    return round(points, 2)
