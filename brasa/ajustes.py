# =====================================================================
# ajustes.py
# The ONE place the site-wide SCORING SETTINGS are read and changed:
# every option of every scored variable (Tipo de Carne, Cocción,
# Superficie, Local, Rol) and its weight. They live in accounts.db's
# `categorias` table (see accounts_schema.sql) and staff change them
# from the backoffice (/backoffice, backoffice.py).
#
# Until Dec 2026 these were dictionaries in config.py
# (TIPO_CARNE_WEIGHTS, COCCION_WEIGHTS...). What stayed in config.py is
# the FORMULA and its labels: the formula runs through eval(), which is
# only safe while a developer, never a web form, writes it. Decision
# and alternatives: docs/adr/0004-scoring-settings-live-in-the-database.md.
#
# HOW THE REST OF THE APP USES THIS
#     puntos = ajustes.cargar_puntos(accounts_db)   # one snapshot
#     puntos.opciones("coccion")                    # what a form offers
#     puntos.calcular_puntos(tipos, coccion, superficie, local, rol)
# A Puntos snapshot is read ONCE per request (app.py's current_puntos())
# and passed down, e.g. to asado_record.create(). One snapshot per save
# means every weight frozen onto one asado comes from the same moment,
# even if staff save a change in the backoffice at that very second.
#
# RETIRED OPTIONS ("retirada", activa = 0) are never deleted. They stop
# being OFFERED for new asados, but they stay KNOWN: an old asado that
# used one keeps showing it, and can still be edited and saved with it
# (at its last weight). That's why there are two questions below,
# "is it known?" and "is it active?".
#
# Like asado_record.py, this module never imports app.py, so scripts
# (manage.py seed) and the smoke test can use it directly.
# =====================================================================

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from brasa.accounts import now_timestamp
from brasa.config import VARIABLE_LABELS, evaluate_formula

# The five variables, in the formula's own order (config.py's labels).
VARIABLES = tuple(VARIABLE_LABELS)

PESO_MINIMO = 0
PESO_MAXIMO = 10
PESO_DECIMALES = 2
NOMBRE_MAXIMO = 60       # characters; the longest today is 35
ICONO_MAXIMO = 16        # characters: some emoji are several code points (🧑‍🍳 is 3)

# The section name every Puntos change is logged under (ajustes_registro.seccion).
SECCION_PUNTOS = "Puntos"


class AjusteInvalido(Exception):
    """A proposed change that breaks a rule. The message is Spanish and
    safe to show on the page, like asado_record.AsadoInvalid."""


@dataclass(frozen=True)
class Categoria:
    id: int
    variable: str        # one of VARIABLES
    nombre: str          # the text stored in every group's asados
    peso: float
    icono: str           # Tipo de Carne only; "" when none
    abre_cortes: bool    # Tipo de Carne only: opens the cow / cut picker
    activa: bool
    orden: int


# ---------------------------------------------------------------------
# READING: a snapshot of every category
# ---------------------------------------------------------------------
class Puntos:
    """Every category of every variable, as read at one moment. Has the
    lookups the forms need AND the points calculation itself (which used
    to be config.py's calculate_points())."""

    def __init__(self, categorias):
        self.categorias = sorted(categorias, key=lambda c: (VARIABLES.index(c.variable), c.orden, c.id))
        # Exact-text lookup: the names must match what asados store, byte
        # for byte. (The table's NOCASE only stops near-duplicates being
        # CREATED; it doesn't make "pollo" a valid way to say "Pollo".)
        self._por_nombre = {(c.variable, c.nombre): c for c in self.categorias}

    # --- what exists ---------------------------------------------------
    def de(self, variable, incluir_retiradas=True):
        """Every category of one variable, in display order."""
        return [c for c in self.categorias
                if c.variable == variable and (incluir_retiradas or c.activa)]

    def buscar(self, variable, nombre):
        """The Categoria with exactly this name, or None."""
        return self._por_nombre.get((variable, nombre))

    def conoce(self, variable, nombre):
        """Known at all - active OR retired. An old asado's stored value
        passes this even after the option has been retired."""
        return (variable, nombre) in self._por_nombre

    def esta_activa(self, variable, nombre):
        c = self.buscar(variable, nombre)
        return c is not None and c.activa

    def opciones(self, variable, ademas=()):
        """What a dropdown offers: the ACTIVE options in order, plus any
        retired one listed in `ademas` (the values an asado being edited
        already has - see the module header). Returns Categoria objects,
        so a template can mark the retired ones."""
        ademas = set(ademas)
        return [c for c in self.de(variable) if c.activa or c.nombre in ademas]

    # --- the descriptive bits Tipo de Carne carries ----------------------
    @property
    def categorias_con_despiece(self):
        """Tipo de Carne names that open the cow diagram / cut picker
        (was config.py's CATEGORIAS_CON_DESPIECE). Retired ones
        included: an old asado that has one keeps its cuts."""
        return [c.nombre for c in self.de("carne") if c.abre_cortes]

    @property
    def iconos_tipo_carne(self):
        """{Tipo de Carne name: emoji}, for those that have one (was
        config.py's ICONOS_TIPO_CARNE)."""
        return {c.nombre: c.icono for c in self.de("carne") if c.icono}

    # --- weights ---------------------------------------------------------
    def pesos(self, variable):
        """{name: weight} for one variable, retired ones included (an old
        asado being re-saved still needs its weight)."""
        return {c.nombre: c.peso for c in self.de(variable)}

    def _peso(self, variable, nombre):
        # Falls back to 1 for an unknown name, exactly as config.py's
        # .get(name, 1) did. Saving never gets here with an unknown name
        # (asado_record refuses it first); this only keeps the live
        # preview (/api/points) from erroring on a hand-typed URL.
        c = self.buscar(variable, nombre)
        return c.peso if c is not None else 1

    def tipo_carne_weights(self, tipos_carne):
        """{name: weight} for EVERY selected Tipo de Carne, so each can be
        frozen on its own row (asado_tipo_carne.tipo_carne_weight)."""
        return {tc: self._peso("carne", tc) for tc in tipos_carne}

    def shared_weights(self, tipos_carne, coccion, superficie, local):
        """The 4 weights every participant of one asado shares. "carne" is
        the MAX among the selected Tipos de Carne: several never stack or
        average, only the biggest one counts."""
        return {
            "carne": max(self.tipo_carne_weights(tipos_carne).values(), default=1),
            "coccion": self._peso("coccion", coccion),
            "superficie": self._peso("superficie", superficie),
            "local": self._peso("local", local),
        }

    def rol_weight(self, rol):
        """The one per-participant weight."""
        return self._peso("rol", rol)

    def calcular_puntos(self, tipos_carne, coccion, superficie, local, rol):
        """Points for ONE participant of ONE asado: these weights, put
        through config.py's FORMULA. The only place points are worked out
        - saving (asado_record) and the live preview (/api/points) both
        call this."""
        variables = self.shared_weights(tipos_carne, coccion, superficie, local)
        variables["rol"] = self.rol_weight(rol)
        return evaluate_formula(variables)


def cargar_puntos(accounts_db):
    """Reads every category from accounts.db into a Puntos snapshot."""
    rows = accounts_db.execute(
        "SELECT id, variable, nombre, peso, icono, abre_cortes, activa, orden FROM categorias"
    ).fetchall()
    return Puntos([
        Categoria(id=r["id"], variable=r["variable"], nombre=r["nombre"], peso=r["peso"],
                  icono=r["icono"] or "", abre_cortes=bool(r["abre_cortes"]),
                  activa=bool(r["activa"]), orden=r["orden"])
        for r in rows
    ])


# ---------------------------------------------------------------------
# FORMATTING AND PARSING A WEIGHT
# ---------------------------------------------------------------------
def fmt_peso(peso):
    """A weight the Chilean way, without trailing zeros:
    0.7 -> "0,7", 1.0 -> "1", 0.25 -> "0,25"."""
    texto = f"{peso:.{PESO_DECIMALES}f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def parse_peso(texto):
    """
    A weight typed into the backoffice -> float. Accepts a comma or a
    point as the decimal mark ("0,85" and "0.85" - see CLAUDE.md,
    "Decimal input accepts ',' as well as '.'"). Raises AjusteInvalido
    unless it's a number from 0 to 10 with at most 2 decimals.

    Decimal rather than float for the CHECKING: float("0.1") is really
    0.1000000000000000055..., so counting its decimals would be
    unreliable. Decimal keeps exactly what was typed.
    """
    limpio = (texto or "").strip().replace(",", ".")
    try:
        valor = Decimal(limpio)
    except InvalidOperation:
        raise AjusteInvalido(f"«{texto}» no es un número.")
    if not valor.is_finite():
        raise AjusteInvalido(f"«{texto}» no es un número.")
    if valor < PESO_MINIMO or valor > PESO_MAXIMO:
        raise AjusteInvalido(f"El peso debe estar entre {PESO_MINIMO} y {PESO_MAXIMO} (escribiste {texto}).")
    if -valor.normalize().as_tuple().exponent > PESO_DECIMALES:
        raise AjusteInvalido(f"El peso admite como máximo {PESO_DECIMALES} decimales (escribiste {texto}).")
    return float(valor)


# ---------------------------------------------------------------------
# CHANGING: review, then save
# ---------------------------------------------------------------------
# Every change goes through two steps, both reading the SAME submitted
# form: "revisar" shows what would change (old -> new) without writing,
# and "guardar" works it out AGAIN from the database as it is at that
# moment, then writes. Working it out again, rather than trusting the
# confirmation page's copy, means two staff saving at once can't
# silently undo each other: each save compares against what's really
# stored now.

@dataclass(frozen=True)
class Cambio:
    """One field of one category, old -> new, in words a person reads.
    `columna`/`valor` are what gets written (None for a new category)."""
    categoria_id: int        # None for a NEW category
    variable: str
    nombre: str
    campo: str               # "Peso", "Ícono", "Abre el selector de cortes", "Estado", "Nueva categoría"
    antes: str               # None for a new category
    despues: str
    columna: str = None      # the categorias column to UPDATE
    valor: object = None     # the value to write there

    @property
    def objeto(self):
        """"Cocción · Gas" - what the log and the pages call it."""
        return f"{VARIABLE_LABELS[self.variable]} · {self.nombre}"


def _si_no(flag):
    return "Sí" if flag else "No"


def _estado(flag):
    return "Activa" if flag else "Retirada"


def _icono(texto):
    return texto or "(ninguno)"


def _cambios_de_edicion(puntos, form):
    """The changes in an "editar" submission: one section's table, every
    row listed in `filas`. A checkbox that isn't ticked sends nothing, so
    only rows named in `filas` are read at all - a row missing from the
    form is "not part of this submission", never "untick everything"."""
    variable = form.get("variable")
    if variable not in VARIABLES:
        raise AjusteInvalido("Sección desconocida.")
    por_id = {c.id: c for c in puntos.de(variable)}
    cambios = []
    activas_despues = {c.id for c in por_id.values() if c.activa}
    for raw in form.getlist("filas"):
        try:
            c = por_id[int(raw)]
        except (ValueError, KeyError):
            raise AjusteInvalido("Una de las filas ya no existe. Vuelve a cargar la página.")
        peso = parse_peso(form.get(f"peso-{c.id}"))
        if peso != c.peso:
            cambios.append(Cambio(c.id, variable, c.nombre, "Peso", fmt_peso(c.peso), fmt_peso(peso), "peso", peso))
        activa = form.get(f"activa-{c.id}") == "1"
        if activa != c.activa:
            cambios.append(Cambio(c.id, variable, c.nombre, "Estado", _estado(c.activa), _estado(activa),
                                  "activa", int(activa)))
            (activas_despues.add if activa else activas_despues.discard)(c.id)
        if variable == "carne":
            icono = (form.get(f"icono-{c.id}") or "").strip()
            if len(icono) > ICONO_MAXIMO:
                raise AjusteInvalido(f"El ícono de {c.nombre} es demasiado largo: usa un solo emoji.")
            if icono != c.icono:
                cambios.append(Cambio(c.id, variable, c.nombre, "Ícono", _icono(c.icono), _icono(icono),
                                      "icono", icono or None))
            abre = form.get(f"abre_cortes-{c.id}") == "1"
            if abre != c.abre_cortes:
                cambios.append(Cambio(c.id, variable, c.nombre, "Abre el selector de cortes",
                                      _si_no(c.abre_cortes), _si_no(abre), "abre_cortes", int(abre)))
    # Every asado needs a value for every variable, so each needs at
    # least one option left to pick from.
    if not activas_despues:
        raise AjusteInvalido(f"{VARIABLE_LABELS[variable]} necesita al menos una opción activa.")
    return cambios


def _cambio_nueva(puntos, form):
    """The single change in a "nueva" submission: a new category."""
    variable = form.get("variable")
    if variable not in VARIABLES:
        raise AjusteInvalido("Sección desconocida.")
    nombre = " ".join((form.get("nombre") or "").split())   # trims and collapses inner spaces
    if not nombre:
        raise AjusteInvalido("Falta el nombre de la nueva opción.")
    if len(nombre) > NOMBRE_MAXIMO:
        raise AjusteInvalido(f"El nombre es demasiado largo (máximo {NOMBRE_MAXIMO} caracteres).")
    existente = next((c for c in puntos.de(variable) if c.nombre.lower() == nombre.lower()), None)
    if existente is not None:
        if existente.activa:
            raise AjusteInvalido(f"{VARIABLE_LABELS[variable]} ya tiene una opción «{existente.nombre}».")
        raise AjusteInvalido(f"«{existente.nombre}» ya existe pero está retirada: reactívala en la tabla.")
    peso = parse_peso(form.get("peso"))
    detalle = f"peso {fmt_peso(peso)}"
    icono, abre = None, 0
    if variable == "carne":
        icono = (form.get("icono") or "").strip() or None
        if icono and len(icono) > ICONO_MAXIMO:
            raise AjusteInvalido("El ícono es demasiado largo: usa un solo emoji.")
        abre = int(form.get("abre_cortes") == "1")
        detalle += f", ícono {_icono(icono)}, abre el selector de cortes: {_si_no(abre)}"
    return [Cambio(None, variable, nombre, "Nueva categoría", None, detalle,
                   valor={"peso": peso, "icono": icono, "abre_cortes": abre})]


def revisar(puntos, form):
    """What a submitted backoffice form WOULD change, without writing:
    a list of Cambio (empty if nothing differs). Raises AjusteInvalido."""
    accion = form.get("accion")
    if accion == "editar":
        return _cambios_de_edicion(puntos, form)
    if accion == "nueva":
        return _cambio_nueva(puntos, form)
    raise AjusteInvalido("Acción desconocida.")


# Which columns a Cambio may write. A whitelist, because the column name
# is put INTO the SQL text (placeholders only work for values) - same
# reasoning as Resumen's RESUMEN_SORT_COLUMNS.
_COLUMNAS_EDITABLES = {"peso", "icono", "abre_cortes", "activa"}


def guardar(accounts_db, form, account_id, actor):
    """
    Applies a submitted form: works the changes out again against the
    database as it is NOW (see the note above Cambio), writes them and
    one ajustes_registro row per change, in ONE transaction, and commits.
    Returns the list of Cambio written (empty = nothing to do).
    Raises AjusteInvalido having written nothing.
    """
    cambios = revisar(cargar_puntos(accounts_db), form)
    if not cambios:
        return []
    ahora = now_timestamp()
    try:
        for c in cambios:
            if c.categoria_id is None:
                orden = accounts_db.execute(
                    "SELECT COALESCE(MAX(orden), 0) + 1 FROM categorias WHERE variable = ?", (c.variable,)
                ).fetchone()[0]
                accounts_db.execute(
                    "INSERT INTO categorias (variable, nombre, peso, icono, abre_cortes, activa, orden) "
                    "VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (c.variable, c.nombre, c.valor["peso"], c.valor["icono"], c.valor["abre_cortes"], orden),
                )
            else:
                if c.columna not in _COLUMNAS_EDITABLES:
                    raise AjusteInvalido("Campo no editable.")
                accounts_db.execute(f"UPDATE categorias SET {c.columna} = ? WHERE id = ?",
                                    (c.valor, c.categoria_id))
            accounts_db.execute(
                "INSERT INTO ajustes_registro (created_at, account_id, actor, seccion, objeto, campo, antes, despues) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ahora, account_id, actor, SECCION_PUNTOS, c.objeto, c.campo, c.antes, c.despues),
            )
        accounts_db.commit()
    except Exception:
        accounts_db.rollback()
        raise
    return cambios


def registro(accounts_db, limite=300):
    """The most recent backoffice changes, newest first."""
    return accounts_db.execute(
        "SELECT created_at, actor, seccion, objeto, campo, antes, despues "
        "FROM ajustes_registro ORDER BY id DESC LIMIT ?", (limite,)
    ).fetchall()
