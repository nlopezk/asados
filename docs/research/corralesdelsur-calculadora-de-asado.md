# Corrales del Sur: Calculadora de Asado

| | |
|---|---|
| Source | Corrales del Sur (Chilean butcher, Shopify store), "Calculadora de Asado: ¿Cuánta Carne por Persona?", https://www.corralesdelsur.cl/pages/calculadora-de-asado (page created 2026-08-06, last updated 2026-11-25) |
| Original | `references/web/2026-12-03-corralesdelsur-calculadora/`: `page.json` (Shopify's JSON for the page, the one URL Cloudflare lets a script fetch), `body.html`, `script0.js` (the calculator), `script1.js` (schema.org JSON-LD), `page-text.txt` (the visible text) |
| Licence | All rights reserved, no licence. **Look, don't copy**: the numbers and rules below are facts we may reuse, but the JavaScript, markup and wording must not be copied into this repo. |
| Read | 2026-12-03, Claude, from the downloaded script (verbatim) and page text |
| Used for | The first version of Brasa's own calculator (`/calculadora`), which starts from these parameters before the user swaps in their own |

## Summary

A one-page planner: you enter how many men, women and children are
coming, plated lunch or "picoteo", charcoal or gas, and which meats;
it answers with kilos of meat split by type, plus charcoal, bread,
drinks, salads and salt. Most of the page is a shop: every result is
tied to a product, a price and an add-to-cart link. The maths itself
is small and fully contained in one inline script.

## Findings: the calculation (from `script0.js`, verbatim logic)

**Inputs**
- Hombres, Mujeres, Niños ("hasta ~12 años"): steppers, 0-80 each,
  defaults 4 / 4 / 0.
- Tipo de asado: "Almuerzo al plato" (default) or "Picoteo / al pan".
- Parrilla: "Carbón" (default) or "Gas".
- Carnes, any of: Vacuno, Cerdo, Embutidos (checked by default), Pollo
  (unchecked). None checked counts as Vacuno only.

**Meat**
- Grams per "portion": plato 450 g, picoteo 275 g.
- Portions: men count 1, women 0.7, children 0.5.
  `porciones = hombres + 0.7 × mujeres + 0.5 × niños`
- `total kg = grams per portion × porciones / 1000`.
- Split between the chosen meats by fixed weights: vacuno 45,
  cerdo 20, pollo 20, embutidos 15, each divided by the sum of the
  CHOSEN weights. Example: vacuno + cerdo only gives 45/65 and 20/65.
- With 0 people it shows "Agrega al menos una persona" and nothing else.

**Extras**
- Charcoal, only with Carbón: total meat kg rounded UP to the next
  0.5 kg, minimum 3 kg (1 kg of charcoal per kg of meat).
- Bread: adults × (1 for plato, 2 for picoteo) + 1 per child, rounded up.
- Soft drink / water: 0.5 L per person, rounded up to 0.5 L.
- Beer / wine: 0.75 L per adult, rounded up to 0.5 L, shown as "~".
- Salads: 1 per 4 people, rounded up, minimum 1.
- Salt: 15 g per kg of meat, rounded.
- A tip line: charcoal "light it 30-40 min before; meat goes on when
  the embers are grey, not flaming"; gas "preheat 10-15 min". Adds a
  note about children at ~50% when any are counted.

**Display**
- Weights under 1 kg shown in grams (to 10 g), otherwise one decimal kg.
- The headline is the total kg; results recalculate live once shown.

**Shop layer (not relevant to us)**: per-meat product packs, three
bundles (Esencial / Clásico / Premium) with CLP prices, a charcoal pack
chosen by size (10 kg bag above 5 kg, else 2.5 kg), and cart links.
Quantities are packs rounded up: `max(1, ceil(needed / pack kg))`.

## Findings: the method text (page prose)

- Reference table, raw weight with bone/fat (g per person):

  | Tipo | Hombre | Mujer | Niño |
  |---|---|---|---|
  | Almuerzo al plato | 400-500 | 300-350 | 200-250 |
  | Picoteo / al pan | 250-300 | 180-220 | 130-160 |
  | Con muchos acompañamientos | 350 | 250 | 170 |

- Boneless cuts: 10-15 % less.
- Long asados (several rounds, thick cuts): 1.5-2 kg charcoal per kg.
- Fiestas Patrias / "to be safe": 500 g or more per adult, round up;
  1-2 anticuchos and 1 choripán per person as a starter (2 if the
  choripán is the main starter).
- Grill cuts it recommends: lomo vetado, lomo liso, entraña, punta de
  ganso (picanha); asado de tira and estomaguillo for big groups. All
  of these are in our own `CORTES_VACUNO` list.

## Where the code and the prose disagree

Worth knowing before reusing either:
- **Children's bread**: the prose says half a marraqueta; the code
  counts 1.
- **Salad**: the prose says a 150 g portion per person; the code says
  one salad per 4 people.
- **"Con muchos acompañamientos"** and **long asados** are in the prose
  only; the calculator has no option for either.
- The code uses single values (450 g, ×0.7, ×0.5) where the prose gives
  ranges; 450/315/225 sits inside the plato ranges.

## Not applicable / rejected

- Everything shop-related: products, prices, bundles, cart links.
- Copying the script or markup (no licence, see above). Our version is
  written from scratch in Python, from the rules listed here.
- The split by sex (women ×0.7) is this source's model, kept in the
  first version only because it IS the source; it's the first
  parameter the user may want to replace (e.g. by appetite).
