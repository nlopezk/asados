# =====================================================================
# ajustes_perfil.py
# The ONE place the PROFILE SETTINGS are read and changed: the levels
# ("El camino del fuego": a name per points threshold) and the badges
# (what each one counts, and how many it takes). They live in
# accounts.db's `niveles` and `insignias` tables (accounts_schema.sql),
# and staff change them from the backoffice (/backoffice/perfil).
#
# Until Dec 2026 they were config.py's LEVELS and badges.py's BADGES
# list. The sibling module ajustes.py does the same job for the scoring
# weights; this one follows its patterns on purpose (a snapshot read
# once, a two-step save that works the changes out again, every change
# logged in ajustes_registro).
#
# ONE BIG DIFFERENCE FROM THE WEIGHTS: nothing here is frozen. A
# member's level and badges are COMPUTED on every profile visit from
# what's already recorded, so a change applies AT ONCE to everybody,
# including levels and badges already reached. Lower a badge's goal and
# more people have it; raise it and some lose it. The confirmation page
# says so before anything is saved.
#
# WHAT STAFF CAN'T CHANGE: what a badge COUNTS (its `tipo`: asados,
# times in charge of the fire, distinct cuts...). Counting something
# new means new code in badges.py, so the list of tipos is fixed here.
# Staff choose the goal, the name, the medal and the icon, and can add
# a new badge of an existing tipo ("Cien asados").
#
# THE TEXTS A MEMBER READS ("Se gana con 10 asados confirmados.",
# "Llegó a los 10 asados en «...»") are WRITTEN FROM tipo + goal by
# regla() and historia() below, never typed in the backoffice. That way
# changing a goal can't leave a sentence quoting the old number.
#
# Like ajustes.py, this module never imports app.py, so the smoke test
# and scripts can use it directly.
# =====================================================================

import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from brasa.accounts import now_timestamp
from brasa.config import FIRE_ROLE

# The section every change here is logged under (ajustes_registro.seccion).
SECCION_PERFIL = "Perfil"

NOMBRE_MAXIMO = 40          # characters; the longest today is 19
DESDE_MAXIMO = 100000       # points; level 5 is at 100 today
META_MAXIMA = 1000          # matches the insignias CHECK
NIVELES_MAXIMOS = 20


class AjusteInvalido(Exception):
    """A proposed change that breaks a rule. Spanish, safe to show."""


# ---------------------------------------------------------------------
# THE FIXED PARTS: what a badge can count, its medals, its icons
# ---------------------------------------------------------------------
# tipo -> (label staff read in the backoffice,
#          how "what's missing" is said, singular and plural).
# "tenure" is measured in DAYS (its progress bar moves every day), so
# its unit is days even though its goal is in years.
TIPOS = {
    "asados": ("Asados confirmados", ("asado", "asados")),
    "fire": ("Veces a cargo del fuego", ("vez a cargo del fuego", "veces a cargo del fuego")),
    "streak": ("Meses seguidos con asado", ("mes seguido", "meses seguidos")),
    "cuts": ("Cortes de vacuno distintos", ("corte distinto", "cortes distintos")),
    "places": ("Lugares distintos", ("lugar distinto", "lugares distintos")),
    "photos": ("Fotos subidas", ("foto", "fotos")),
    "tenure": ("Años en Brasa", ("día", "días")),
}

# The medal colours, and the words a member reads ("Insignia de oro").
MEDALLAS = {"gold": "Oro", "silver": "Plata", "bronze": "Cobre"}

# The icons a badge may use: names that exist in templates/_icons.html
# (Lucide). A fixed list rather than free text, so a typo can't leave a
# medal with no picture. To offer another icon, add it to _icons.html
# first, then here.
ICONOS = ("users", "medal", "award", "trophy", "chef-hat", "hand", "calendar-check",
          "beef", "map", "camera", "cake", "calendar-heart")

# Spanish feminine ordinals, for "por décima vez" / "su tercera foto".
_ORDINALES = {2: "segunda", 3: "tercera", 4: "cuarta", 5: "quinta", 6: "sexta",
              7: "séptima", 8: "octava", 9: "novena", 10: "décima"}
_NUMEROS = {1: "un", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco",
            6: "seis", 7: "siete", 8: "ocho", 9: "nueve", 10: "diez"}


def _plural(n, uno, varios):
    return uno if n == 1 else varios


def _anos(n):
    """"un año", "dos años", "12 años"."""
    return f"{_NUMEROS.get(n, n)} {_plural(n, 'año', 'años')}"


def regla(tipo, n):
    """How to earn the badge, in one sentence. Shown while it isn't
    earned, and in the profile's "?" sheet."""
    if tipo == "asados":
        return "Se gana con el primer asado confirmado." if n == 1 else f"Se gana con {n} asados confirmados."
    if tipo == "fire":
        if n == 1:
            return f"Se gana la primera vez que estás a cargo del fuego (rol {FIRE_ROLE})."
        return f"Se gana estando {n} veces a cargo del fuego (rol {FIRE_ROLE})."
    if tipo == "streak":
        return f"Se gana yendo a asados {n} {_plural(n, 'mes seguido', 'meses seguidos')}."
    if tipo == "cuts":
        return f"Se gana estando en asados con {n} {_plural(n, 'corte de vacuno distinto', 'cortes de vacuno distintos')}."
    if tipo == "places":
        return f"Se gana yendo a asados en {n} {_plural(n, 'lugar distinto', 'lugares distintos')}."
    if tipo == "photos":
        return f"Se gana subiendo {n} {_plural(n, 'foto', 'fotos')} a asados confirmados."
    if tipo == "tenure":
        return f"Se gana al cumplir {_anos(n)} en Brasa."
    raise ValueError(f"tipo desconocido: {tipo}")


def historia(tipo, n):
    """How it was earned, for the badge's sheet and "Su historia".
    "{asado}" is left in for badges.compute() to fill with the name of
    the asado that completed it. These reproduce, word for word, the
    stories the first twelve badges had in badges.py."""
    if tipo == "asados":
        if n == 1:
            return "Su primer asado confirmado fue «{asado}»."
        if n >= 25:
            return f"Cumplió {n} asados en «{{asado}}»."
        return f"Llegó a los {n} asados en «{{asado}}»."
    if tipo == "fire":
        if n == 1:
            return "Estuvo a cargo del fuego por primera vez en «{asado}»."
        if n in _ORDINALES:
            return f"Estuvo a cargo del fuego por {_ORDINALES[n]} vez en «{{asado}}»."
        return f"Llegó a {n} veces a cargo del fuego en «{{asado}}»."
    if tipo == "streak":
        return f"Fue a asados {n} {_plural(n, 'mes seguido', 'meses seguidos')}; la racha se completó en «{{asado}}»."
    if tipo == "cuts":
        return f"Llegó a {n} {_plural(n, 'corte distinto', 'cortes distintos')} en «{{asado}}»."
    if tipo == "places":
        return f"Llegó a {n} {_plural(n, 'lugar distinto', 'lugares distintos')} en «{{asado}}»."
    if tipo == "photos":
        if n == 1:
            return "Subió su primera foto en «{asado}»."
        if n in _ORDINALES:
            return f"Subió su {_ORDINALES[n]} foto en «{{asado}}»."
        return f"Llegó a {n} fotos en «{{asado}}»."
    if tipo == "tenure":
        return f"Cumplió {_anos(n)} en Brasa."
    raise ValueError(f"tipo desconocido: {tipo}")


def hito(tipo, n):
    """How the badge shows in "Su historia": an anniversary (copper), a
    first time (green) or a prize (burgundy)."""
    if tipo == "tenure":
        return "anniversary"
    if n == 1 and tipo in ("asados", "fire", "photos"):
        return "first"
    return "prize"


# ---------------------------------------------------------------------
# READING
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Nivel:
    id: int
    numero: int          # its place, sorted by `desde` (1 = lowest); not stored
    nombre: str
    desde: float


@dataclass(frozen=True)
class Insignia:
    id: str
    nombre: str
    tipo: str
    meta: int
    medalla: str
    icono: str
    activa: bool
    orden: int

    @property
    def regla(self):
        return regla(self.tipo, self.meta)

    @property
    def unidad(self):
        return TIPOS[self.tipo][1]


def cargar_niveles(accounts_db):
    """Every level, lowest first, numbered 1, 2, 3..."""
    rows = accounts_db.execute("SELECT id, nombre, desde FROM niveles ORDER BY desde").fetchall()
    return [Nivel(r["id"], i, r["nombre"], r["desde"]) for i, r in enumerate(rows, start=1)]


def cargar_insignias(accounts_db, incluir_retiradas=True):
    """Every badge, in display order."""
    rows = accounts_db.execute(
        "SELECT id, nombre, tipo, meta, medalla, icono, activa, orden FROM insignias ORDER BY orden, id"
    ).fetchall()
    insignias = [Insignia(r["id"], r["nombre"], r["tipo"], r["meta"], r["medalla"], r["icono"],
                          bool(r["activa"]), r["orden"]) for r in rows]
    return insignias if incluir_retiradas else [i for i in insignias if i.activa]


# ---------------------------------------------------------------------
# PARSING what staff type
# ---------------------------------------------------------------------
def parse_desde(texto):
    """A level's threshold: 0 to DESDE_MAXIMO points, up to 2 decimals,
    ',' or '.' as the decimal mark (CLAUDE.md: Spanish users type '2,5')."""
    texto = (texto or "").strip().replace(",", ".")
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        raise AjusteInvalido(f"«{texto}» no es un número de puntos.")
    if not valor.is_finite() or valor < 0 or valor > DESDE_MAXIMO:
        raise AjusteInvalido(f"Los puntos de un nivel van de 0 a {DESDE_MAXIMO}.")
    if valor != valor.quantize(Decimal("0.01")):
        raise AjusteInvalido("Los puntos de un nivel llevan como mucho 2 decimales.")
    return float(valor)


def parse_meta(texto, tipo):
    """A badge's goal: a whole number from 1 to META_MAXIMA (years, for
    "Años en Brasa", at most 50)."""
    texto = (texto or "").strip()
    if not texto.isdigit():
        raise AjusteInvalido(f"La meta «{texto}» tiene que ser un número entero.")
    valor = int(texto)
    maximo = 50 if tipo == "tenure" else META_MAXIMA
    if not 1 <= valor <= maximo:
        raise AjusteInvalido(f"La meta va de 1 a {maximo}.")
    return valor


def _nombre(texto, que):
    nombre = " ".join((texto or "").split())
    if not nombre:
        raise AjusteInvalido(f"Falta el nombre {que}.")
    if len(nombre) > NOMBRE_MAXIMO:
        raise AjusteInvalido(f"El nombre es demasiado largo (máximo {NOMBRE_MAXIMO} caracteres).")
    return nombre


def fmt_desde(valor):
    """10.0 -> "10", 2.5 -> "2,5": how a threshold is shown and logged."""
    texto = f"{valor:.2f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


# ---------------------------------------------------------------------
# WORKING OUT A CHANGE (nothing written)
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Cambio:
    """One field of one level or badge, old -> new, in words a person
    reads. `tabla`/`fila`/`columna`/`valor` say what gets written."""
    tabla: str           # "niveles" or "insignias"
    fila: object         # the row's id; None for a new one
    objeto: str          # "Nivel · Parrillero", "Insignia · Diez asados"
    campo: str
    antes: str
    despues: str
    columna: str = None  # the column to UPDATE; "borrar" to delete; None for a new row
    valor: object = None


def _cambios_niveles(niveles, form):
    por_id = {n.id: n for n in niveles}
    cambios, resultado = [], {n.id: (n.nombre, n.desde) for n in niveles}
    for raw in form.getlist("filas"):
        try:
            n = por_id[int(raw)]
        except (ValueError, KeyError):
            raise AjusteInvalido("Uno de los niveles ya no existe. Vuelve a cargar la página.")
        objeto = f"Nivel · {n.nombre}"
        if form.get(f"borrar-{n.id}") == "1":
            cambios.append(Cambio("niveles", n.id, objeto, "Nivel", f"desde {fmt_desde(n.desde)} puntos",
                                  "(quitado)", "borrar"))
            del resultado[n.id]
            continue
        nombre = _nombre(form.get(f"nombre-{n.id}"), "del nivel")
        desde = parse_desde(form.get(f"desde-{n.id}"))
        if nombre != n.nombre:
            cambios.append(Cambio("niveles", n.id, objeto, "Nombre", n.nombre, nombre, "nombre", nombre))
        if desde != n.desde:
            cambios.append(Cambio("niveles", n.id, objeto, "Desde (puntos)", fmt_desde(n.desde),
                                  fmt_desde(desde), "desde", desde))
        resultado[n.id] = (nombre, desde)
    _validar_niveles(resultado.values())
    return cambios


def _cambio_nivel_nuevo(niveles, form):
    nombre = _nombre(form.get("nombre"), "del nuevo nivel")
    desde = parse_desde(form.get("desde"))
    if len(niveles) >= NIVELES_MAXIMOS:
        raise AjusteInvalido(f"Ya hay {NIVELES_MAXIMOS} niveles, el máximo.")
    _validar_niveles([(n.nombre, n.desde) for n in niveles] + [(nombre, desde)])
    return [Cambio("niveles", None, f"Nivel · {nombre}", "Nuevo nivel", None,
                   f"desde {fmt_desde(desde)} puntos", valor={"nombre": nombre, "desde": desde})]


def _validar_niveles(niveles):
    """The rules the whole list must keep after a change: someone always
    has a level (the lowest starts at 0), and two levels can't start at
    the same number of points (which one would you be?)."""
    desdes = [desde for _, desde in niveles]
    if not desdes or min(desdes) != 0:
        raise AjusteInvalido("El primer nivel tiene que empezar en 0 puntos: así todos tienen un nivel.")
    if len(set(desdes)) != len(desdes):
        raise AjusteInvalido("Dos niveles no pueden empezar en los mismos puntos.")


def _cambios_insignias(insignias, form):
    por_id = {i.id: i for i in insignias}
    nombres = {i.id: i.nombre for i in insignias}
    cambios = []
    for raw in form.getlist("filas"):
        i = por_id.get(raw)
        if i is None:
            raise AjusteInvalido("Una de las insignias ya no existe. Vuelve a cargar la página.")
        objeto = f"Insignia · {i.nombre}"
        nombre = _nombre(form.get(f"nombre-{i.id}"), "de la insignia")
        meta = parse_meta(form.get(f"meta-{i.id}"), i.tipo)
        medalla = form.get(f"medalla-{i.id}")
        icono = form.get(f"icono-{i.id}")
        activa = form.get(f"activa-{i.id}") == "1"
        if medalla not in MEDALLAS:
            raise AjusteInvalido("Medalla desconocida.")
        if icono not in ICONOS:
            raise AjusteInvalido("Ícono desconocido.")
        if nombre != i.nombre:
            cambios.append(Cambio("insignias", i.id, objeto, "Nombre", i.nombre, nombre, "nombre", nombre))
            nombres[i.id] = nombre
        if meta != i.meta:
            cambios.append(Cambio("insignias", i.id, objeto, "Meta", f"{i.meta} · {i.regla}",
                                  f"{meta} · {regla(i.tipo, meta)}", "meta", meta))
        if medalla != i.medalla:
            cambios.append(Cambio("insignias", i.id, objeto, "Medalla", MEDALLAS[i.medalla],
                                  MEDALLAS[medalla], "medalla", medalla))
        if icono != i.icono:
            cambios.append(Cambio("insignias", i.id, objeto, "Ícono", i.icono, icono, "icono", icono))
        if activa != i.activa:
            cambios.append(Cambio("insignias", i.id, objeto, "Estado",
                                  "Activa" if i.activa else "Retirada",
                                  "Activa" if activa else "Retirada", "activa", int(activa)))
    vistos = [n.lower() for n in nombres.values()]
    if len(set(vistos)) != len(vistos):
        raise AjusteInvalido("Dos insignias no pueden llamarse igual.")
    return cambios


def _cambio_insignia_nueva(insignias, form):
    tipo = form.get("tipo")
    if tipo not in TIPOS:
        raise AjusteInvalido("Elige qué cuenta la insignia.")
    nombre = _nombre(form.get("nombre"), "de la nueva insignia")
    if any(i.nombre.lower() == nombre.lower() for i in insignias):
        raise AjusteInvalido(f"Ya hay una insignia «{nombre}».")
    meta = parse_meta(form.get("meta"), tipo)
    medalla, icono = form.get("medalla"), form.get("icono")
    if medalla not in MEDALLAS:
        raise AjusteInvalido("Medalla desconocida.")
    if icono not in ICONOS:
        raise AjusteInvalido("Ícono desconocido.")
    detalle = f"{regla(tipo, meta)} Medalla de {MEDALLAS[medalla].lower()}, ícono {icono}."
    return [Cambio("insignias", None, f"Insignia · {nombre}", "Nueva insignia", None, detalle,
                   valor={"nombre": nombre, "tipo": tipo, "meta": meta, "medalla": medalla, "icono": icono})]


def revisar(accounts_db, form):
    """What a submitted backoffice form WOULD change, without writing: a
    list of Cambio (empty if nothing differs). Raises AjusteInvalido."""
    que, accion = form.get("que"), form.get("accion")
    if que == "niveles":
        niveles = cargar_niveles(accounts_db)
        if accion == "editar":
            return _cambios_niveles(niveles, form)
        if accion == "nuevo":
            return _cambio_nivel_nuevo(niveles, form)
    if que == "insignias":
        insignias = cargar_insignias(accounts_db)
        if accion == "editar":
            return _cambios_insignias(insignias, form)
        if accion == "nueva":
            return _cambio_insignia_nueva(insignias, form)
    raise AjusteInvalido("Acción desconocida.")


# ---------------------------------------------------------------------
# SAVING
# ---------------------------------------------------------------------
# Which columns a Cambio may write, per table. A whitelist, because the
# column name goes INTO the SQL text (placeholders only take values) -
# same reasoning as ajustes.py and Resumen's sort columns.
_COLUMNAS = {"niveles": {"nombre", "desde"},
             "insignias": {"nombre", "meta", "medalla", "icono", "activa"}}


def guardar(accounts_db, form, account_id, actor):
    """Works the changes out again against the database as it is NOW
    (two staff saving at once can't silently undo each other), writes
    them plus one ajustes_registro row each, in ONE transaction. Returns
    the Cambio written; raises AjusteInvalido having written nothing."""
    cambios = revisar(accounts_db, form)
    if not cambios:
        return []
    ahora = now_timestamp()
    # ORDER MATTERS, because `niveles.desde` is UNIQUE and SQLite checks
    # that after EVERY statement, not at the end of the transaction:
    #   1. deletes first, so "remove the level at 25 and move another one
    #      to 25" doesn't trip over the row being removed;
    #   2. every changed `desde` is parked on a temporary, out-of-range
    #      value (well above DESDE_MAXIMO, so it can never be a real one)
    #      before any gets its final value - otherwise swapping two
    #      levels (10 <-> 25) would collide half-way;
    #   3. then the real updates, then the new rows.
    # The log rows are still written in the order staff read them.
    def paso(c):
        if c.columna == "borrar":
            return 0
        if c.fila is None:
            return 2
        return 1
    try:
        for c in cambios:
            if c.tabla == "niveles" and c.columna == "desde":
                accounts_db.execute("UPDATE niveles SET desde = ? WHERE id = ?",
                                    (DESDE_MAXIMO * 1000 + c.fila, c.fila))
        for c in sorted(cambios, key=paso):
            if c.fila is None and c.tabla == "niveles":
                accounts_db.execute("INSERT INTO niveles (nombre, desde) VALUES (?, ?)",
                                    (c.valor["nombre"], c.valor["desde"]))
            elif c.fila is None:
                numero = accounts_db.execute("SELECT COUNT(*) FROM insignias").fetchone()[0] + 1
                nuevo_id = f"insignia-{numero}"
                while accounts_db.execute("SELECT 1 FROM insignias WHERE id = ?", (nuevo_id,)).fetchone():
                    numero += 1
                    nuevo_id = f"insignia-{numero}"
                orden = accounts_db.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM insignias").fetchone()[0]
                v = c.valor
                accounts_db.execute(
                    "INSERT INTO insignias (id, nombre, tipo, meta, medalla, icono, activa, orden) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                    (nuevo_id, v["nombre"], v["tipo"], v["meta"], v["medalla"], v["icono"], orden))
            elif c.columna == "borrar" and c.tabla == "niveles":
                accounts_db.execute("DELETE FROM niveles WHERE id = ?", (c.fila,))
            else:
                if c.columna not in _COLUMNAS[c.tabla]:
                    raise AjusteInvalido("Campo no editable.")
                accounts_db.execute(f"UPDATE {c.tabla} SET {c.columna} = ? WHERE id = ?", (c.valor, c.fila))
        for c in cambios:
            accounts_db.execute(
                "INSERT INTO ajustes_registro (created_at, account_id, actor, seccion, objeto, campo, antes, despues) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ahora, account_id, actor, SECCION_PERFIL, c.objeto, c.campo, c.antes, c.despues),
            )
        accounts_db.commit()
    except Exception:
        accounts_db.rollback()
        raise
    return cambios


def asados_aproximados(desde, promedio):
    """About how many asados a threshold takes at the group's average
    points per asado (for the profile's "?" sheet). None when there's no
    average yet."""
    if not promedio or desde <= 0:
        return None
    return math.ceil(desde / promedio)
