"""
calculadora.py — the "Calculadora de Asado": how much meat, charcoal,
bread and drinks to buy for a given group.

WHERE THE NUMBERS COME FROM
    Version 1 reproduces the rules of Corrales del Sur's public
    calculator, read from that page's own script on 2026-12-03. The
    research note docs/research/corralesdelsur-calculadora-de-asado.md
    lists every rule, where the page's prose disagrees with its code,
    and why nothing was COPIED from it: that page has no licence, so
    this module is written from scratch from the rules (facts), never
    from their JavaScript.

    The plan is for the group to replace these with its OWN parameters.
    That's why every number lives in the PARÁMETROS block right below,
    and the maths underneath only ever reads names from it: changing a
    parameter is an edit to that block and nothing else - the same "one
    place decides" idea as config.py's FORMULA for the points.

WHY PYTHON AND NOT JAVASCRIPT
    The original does its maths in the browser. Here the server does it
    (the page is a plain GET form, like Resumen's filters), for the
    same reason the points preview asks /api/points instead of
    repeating the formula in JS: one implementation can't disagree with
    itself. A result is also a URL you can bookmark or send to the
    group ("this is what we're buying").

NOTHING HERE IS SAVED OR SCORED
    The calculator touches no database and has nothing to do with
    points. It's a planning aid, like the /cortes reference page.
"""

import math
from dataclasses import dataclass, field


# =====================================================================
# PARÁMETROS — change the calculator by editing this block only.
# Every value here is Corrales del Sur's (see the module docstring).
# =====================================================================

# Grams of raw meat (bone and fat included) per "portion", by kind of
# asado. One portion = what one adult man eats; see FACTOR_PERSONA.
GRAMOS_POR_PORCION = {
    "plato": 450,     # a proper sit-down lunch
    "picoteo": 275,   # standing around, meat in bread
}

# How many portions each kind of guest counts as. The source's model:
# women eat ~30% less than men, children (up to ~12) half.
FACTOR_PERSONA = {
    "hombres": 1.0,
    "mujeres": 0.7,
    "ninos": 0.5,
}

# How the total is shared between the meats that get ticked. These are
# RELATIVE weights, not percentages that must add to 100: the share of
# a meat is its weight divided by the sum of the TICKED meats' weights.
# With all four ticked that's 45 / 20 / 20 / 15 %; with only vacuno and
# cerdo it's 45/65 and 20/65.
REPARTO_CARNES = {
    "vacuno": 45,
    "cerdo": 20,
    "pollo": 20,
    "embutidos": 15,
}

# Charcoal: kilos per kilo of meat, never less than a minimum (below
# that, the grill doesn't get properly hot). Gas needs none.
CARBON_KG_POR_KG_CARNE = 1.0
CARBON_KG_MINIMO = 3.0

# Bread (marraquetas) per adult, by kind of asado, and per child.
PAN_POR_ADULTO = {"plato": 1, "picoteo": 2}
PAN_POR_NINO = 1

# Drinks, in litres. Soft drink/water for everyone; beer/wine for adults.
BEBIDA_LITROS_POR_PERSONA = 0.5
ALCOHOL_LITROS_POR_ADULTO = 0.75

# One salad (a bowl) per this many people, at least one.
PERSONAS_POR_ENSALADA = 4

# Grill salt, grams per kilo of meat.
SAL_GRAMOS_POR_KG_CARNE = 15

# Each guest counter goes from 0 to this.
MAX_PERSONAS = 80

# =====================================================================
# Labels and defaults (what the page shows; not part of the maths).
# =====================================================================

# Display data per meat: name, emoji (always shown WITH its name, the
# same rule as the meat icons elsewhere in the app), and a short line
# of examples. The keys must match REPARTO_CARNES.
CARNES = {
    "vacuno": {"nombre": "Vacuno", "icono": "🥩", "ejemplos": "Lomo vetado, lomo liso, punta de ganso"},
    "cerdo": {"nombre": "Cerdo", "icono": "🐖", "ejemplos": "Costillar, chuletas, pulpa"},
    "pollo": {"nombre": "Pollo", "icono": "🍗", "ejemplos": "Trutro, alitas, pechuga"},
    "embutidos": {"nombre": "Embutidos", "icono": "🌭", "ejemplos": "Chorizo, longaniza, prietas"},
}

MODALIDADES = {"plato": "Almuerzo al plato", "picoteo": "Picoteo / al pan"}
PARRILLAS = {"carbon": "Carbón", "gas": "Gas"}

# What the page shows on a first visit (no query string at all).
DEFAULTS = {
    "hombres": 4,
    "mujeres": 4,
    "ninos": 0,
    "modalidad": "plato",
    "parrilla": "carbon",
    "carnes": ("vacuno", "cerdo", "embutidos"),
}

# If the form is submitted with NO meat ticked, count it as vacuno
# alone rather than showing nothing (the source does the same).
CARNE_SI_NINGUNA = "vacuno"


# =====================================================================
# The calculation
# =====================================================================

@dataclass(frozen=True)
class Entrada:
    """What the user asked for, already cleaned (see leer_entrada)."""
    hombres: int
    mujeres: int
    ninos: int
    modalidad: str          # a key of MODALIDADES
    parrilla: str           # a key of PARRILLAS
    carnes: tuple           # keys of CARNES, in CARNES' own order

    @property
    def personas(self):
        return self.hombres + self.mujeres + self.ninos

    @property
    def adultos(self):
        return self.hombres + self.mujeres


@dataclass
class Resultado:
    """Everything the page shows. Quantities are plain numbers; the
    template formats them (fmt_kg, fmt_num)."""
    personas: int
    porciones: float
    carne_total_kg: float
    # One dict per ticked meat: clave, nombre, icono, ejemplos, kg, porcentaje.
    carnes: list = field(default_factory=list)
    carbon_kg: float = None            # None with a gas grill
    pan_unidades: int = 0
    bebida_litros: float = 0.0
    alcohol_litros: float = 0.0        # 0 when there are no adults
    ensaladas: int = 0
    sal_gramos: int = 0


def _redondear_arriba(valor, paso):
    """Round UP to the next multiple of `paso` (e.g. 3.24 -> 3.5 with
    paso 0.5). The inner round() matters: floats can't hold most
    decimals exactly, so 0.5 * 7 may come out as 3.5000000000000004,
    and a plain ceil() would then add a whole extra step."""
    return math.ceil(round(valor / paso, 9)) * paso


def calcular(entrada):
    """
    Turn an Entrada into a Resultado. Returns None when nobody is
    coming (the page then asks for at least one person).

    Pure function: no database, no request, no randomness - which is
    what lets the smoke test check it with plain numbers.
    """
    if entrada.personas == 0:
        return None

    # 1. Portions: each guest counts as a fraction of an adult man.
    porciones = (entrada.hombres * FACTOR_PERSONA["hombres"]
                 + entrada.mujeres * FACTOR_PERSONA["mujeres"]
                 + entrada.ninos * FACTOR_PERSONA["ninos"])
    carne_total_kg = GRAMOS_POR_PORCION[entrada.modalidad] * porciones / 1000

    # 2. Share the total between the ticked meats, by relative weight.
    peso_total = sum(REPARTO_CARNES[c] for c in entrada.carnes)
    carnes = []
    for clave in entrada.carnes:
        fraccion = REPARTO_CARNES[clave] / peso_total
        carnes.append({
            "clave": clave,
            **CARNES[clave],
            "kg": carne_total_kg * fraccion,
            "porcentaje": round(fraccion * 100),
        })

    # 3. Everything else.
    carbon_kg = None
    if entrada.parrilla == "carbon":
        carbon_kg = max(CARBON_KG_MINIMO,
                        _redondear_arriba(carne_total_kg * CARBON_KG_POR_KG_CARNE, 0.5))

    pan = math.ceil(entrada.adultos * PAN_POR_ADULTO[entrada.modalidad]
                    + entrada.ninos * PAN_POR_NINO)

    return Resultado(
        personas=entrada.personas,
        porciones=porciones,
        carne_total_kg=carne_total_kg,
        carnes=carnes,
        carbon_kg=carbon_kg,
        pan_unidades=pan,
        bebida_litros=_redondear_arriba(entrada.personas * BEBIDA_LITROS_POR_PERSONA, 0.5),
        alcohol_litros=_redondear_arriba(entrada.adultos * ALCOHOL_LITROS_POR_ADULTO, 0.5),
        ensaladas=max(1, math.ceil(entrada.personas / PERSONAS_POR_ENSALADA)),
        sal_gramos=round(carne_total_kg * SAL_GRAMOS_POR_KG_CARNE),
    )


# =====================================================================
# Reading the form (a GET query string)
# =====================================================================

def _entero(texto, por_defecto):
    """A guest count from the URL: a whole number from 0 to
    MAX_PERSONAS. Anything else (blank, "abc", "-3", "2.5") falls back
    to the default or is clamped - a URL can hold anything, and a typo
    in one should show a sensible page, not an error."""
    try:
        valor = int(texto)
    except (TypeError, ValueError):
        return por_defecto
    return max(0, min(MAX_PERSONAS, valor))


def leer_entrada(args):
    """
    Build an Entrada from request.args (or any dict-like object with
    .get() and .getlist(), which is what the smoke test passes).

    Never raises. Unknown values for modalidad/parrilla fall back to the
    default; unknown meats are ignored. Only known keys from the
    dictionaries above ever reach the page, so nothing typed into the
    URL is echoed back.

    "First visit" vs "submitted with every meat unticked" look the same
    as far as the meat checkboxes go (an unticked checkbox sends
    nothing), so the form carries a hidden calcular=1: without it we
    show the defaults, with it an empty meat list means CARNE_SI_NINGUNA.
    """
    if not args.get("calcular"):
        return Entrada(
            hombres=DEFAULTS["hombres"], mujeres=DEFAULTS["mujeres"], ninos=DEFAULTS["ninos"],
            modalidad=DEFAULTS["modalidad"], parrilla=DEFAULTS["parrilla"],
            carnes=DEFAULTS["carnes"],
        )

    modalidad = args.get("modalidad")
    if modalidad not in MODALIDADES:
        modalidad = DEFAULTS["modalidad"]
    parrilla = args.get("parrilla")
    if parrilla not in PARRILLAS:
        parrilla = DEFAULTS["parrilla"]

    elegidas = set(args.getlist("carne"))
    # In CARNES' own order, whatever order the URL listed them in, so
    # the result always reads vacuno, cerdo, pollo, embutidos.
    carnes = tuple(c for c in CARNES if c in elegidas) or (CARNE_SI_NINGUNA,)

    return Entrada(
        hombres=_entero(args.get("hombres"), DEFAULTS["hombres"]),
        mujeres=_entero(args.get("mujeres"), DEFAULTS["mujeres"]),
        ninos=_entero(args.get("ninos"), DEFAULTS["ninos"]),
        modalidad=modalidad,
        parrilla=parrilla,
        carnes=carnes,
    )


# =====================================================================
# Formatting for the page (Chilean style: a comma for decimals)
# =====================================================================

def fmt_num(valor):
    """1 decimal at most, comma as the decimal mark, no ",0":
    3.5 -> "3,5", 4.0 -> "4". Chileans write "2,5 kg", and the rest of
    the app already accepts a comma for decimals (see parse_decimal)."""
    redondeado = round(valor, 1)
    if redondeado == int(redondeado):
        return str(int(redondeado))
    return f"{redondeado:.1f}".replace(".", ",")


def fmt_kg(kg):
    """A weight for people buying meat: grams (to the nearest 10 g)
    under a kilo, kilos with one decimal from there up.
    0.43 -> "430 g", 3.24 -> "3,2 kg"."""
    if kg <= 0:
        return "0 kg"
    # round() first, so 0.996 kg reads "1 kg" rather than "1000 g".
    if round(kg, 2) < 1:
        return f"{round(kg * 100) * 10} g"
    return f"{fmt_num(kg)} kg"
