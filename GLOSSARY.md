# Brasa

A friend group's record of the asados they hold together: who came, what
was cooked and how, and the points each participant earned for it.

## Language

### The app and the activity

**Brasa**:
The app's name and brand: what the app calls itself and what its logo
says.
_Avoid_: Asados (as the app's name), Asados App, la app de asados

**Asado**:
One gathering where the group cooks and eats together, which the app
records and scores. Always the activity, never the app.
_Avoid_: evento, juntada, BBQ

### An asado's status

**Asado Planificado**:
An asado that has been put on the calendar but doesn't count yet: it
earns no points and appears in no standings, totals or charts.
_Avoid_: future asado, draft, pending, borrador

**Por confirmar**:
An Asado Planificado whose date has already arrived but that no member
has confirmed yet. Still earns nothing.
_Avoid_: overdue, vencido, pending

**Asado Confirmado**:
An asado last saved by a member on or after its date, so it really
happened as recorded. Only confirmed asados earn points.
_Avoid_: validated, real, done, realizado

**Confirmar**:
A member saving an asado on or after its date, which declares that it
took place as recorded (after correcting it if plans changed). Saving
one dated today or earlier confirms it at once; saving one dated in the
future makes it planned again. This is the moment its points are
worked out.
_Avoid_: validar, aprobar

### Standings

**Posición**:
A member's place in the standings for a period, from their total
points over confirmed asados. Ties share a place (1, 2, 2, 4); people
who share one are listed alphabetically. Worked out in standings.py,
the same on every page.
_Avoid_: rank (fine in code), puesto, lugar (fine in Spanish UI text)

### The profile

**Perfil**:
A member's own page within their group: who they are, what they've
earned and what comes next. Shows the display name, never the login.
_Avoid_: cuenta, user page, dashboard

**Nivel**:
A member's step on "El camino del fuego" (Aprendiz to Leyenda de la
brasa), worked out from their total points. Never stored. Where each
level starts is a setting staff change in the Backoffice (Perfil).
_Avoid_: rango (in code), rank, tier

**Insignia**:
A badge a member earns from what's already recorded (asados,
times a cargo del fuego, cuts, places, photos, years). Worked out on
every visit, never stored; only confirmed asados count. Each one counts
one thing up to a **meta** (its goal); staff set the goal, name, medal
and icon in the Backoffice, and can retire one or add a new one.
_Avoid_: logro, achievement, medalla (the medal is how it's drawn)

**A cargo del fuego**:
Taking part in an asado with the Rol "Asador".
_Avoid_: parrillero (it's also a Nivel's name), cocinero

**Hito**:
One moment in a member's "Su historia" timeline: arriving at Brasa, a
first time, a badge, an anniversary.
_Avoid_: evento, milestone

### Photos

**Foto**:
A picture a member added to one asado. It belongs to that asado only
and records who added it.
_Avoid_: imagen, picture, attachment, adjunto

**Galería**:
All the Fotos of one asado, shown together on its page.
_Avoid_: álbum, carrete

**Portada**:
The one Foto that stands for an asado in lists (the home page's cards):
for now, always the first Foto added to it.
_Avoid_: cover, miniatura, thumbnail (a thumbnail is just a smaller
copy of any Foto, not this role)

### Brasa Wrapped

**Wrapped**:
The group's summary of a period, shown as full-screen cards: in June
the 1st semester (1 Jan – 30 Jun), in December the whole year. It can
be seen for 30 days starting 7 days before the period ends, and counts
only Asados Confirmados.
_Avoid_: resumen anual (Resumen is the standings page), recap, balance

**Boleta**:
The last card of a member's Wrapped, drawn like a shop receipt: their
asados, times as asador, kilos shared, cuts, photos, streak and total
points. The only card that can be shared or downloaded as an image.
_Avoid_: ticket, recibo, tarjeta para compartir

### Running the site

**Backoffice**:
The staff-only part of the site, at /backoffice, where settings shared
by every group are changed: the scoring weights (and later the beef
cuts and the Calculadora's numbers). It is not part of any group.
_Avoid_: admin, panel de administración (a group's **admin** is a
different thing: someone who manages their own group's members)

**Staff**:
A login allowed into the Backoffice. Site-wide, not per group, and only
ever granted from the terminal. A staff login may belong to no group.
_Avoid_: superadmin, admin (see Backoffice)

**Categoría**:
One option of a scored variable, with its weight: "Gas" under Cocción,
"Comensal" under Rol. Its name is the exact text stored in the asados
that use it.
_Avoid_: opción (fine in Spanish UI text, but say Categoría in code and docs)

**Retirada**:
A Categoría no longer offered for new asados. It is never deleted: the
asados that already use it keep showing it and can still be saved with
it, at its last weight.
_Avoid_: borrada, eliminada, desactivada
