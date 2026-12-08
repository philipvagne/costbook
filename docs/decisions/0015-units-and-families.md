# 0015: Units belong to three families, and we convert only inside a family

**Context:** Ingredients are bought and used in many units (cl, l, g, kg, pieces). A wrong conversion gives a wrong cost without any error showing.

**Choice (developer approved, M2 plan 2026-12-04):**
1. **Three families:** volume (base unit ml), weight (base unit g) and count (base unit piece). Every ingredient has exactly one family, fixed when it is created.
2. **Convert only inside a family.** Units: ml, cl, dl, l; g, kg; piece. The table lives in one place in the API (`app/units.py`) and is sent to the front end, which does no unit maths.
3. **No weight to volume or count conversion in M2.** "2 dl flour" against a price per kg needs a density; the app never guesses one. Lemons bought by the kilo are entered as "1 pack of about N pieces", and the form says so next to the count family.
4. **Wording:** the Swedish word for the count unit is "styck". There is no "dussin" unit: a dozen is a pack of 12 pieces.
5. **Pant (deposit) is not part of an ingredient cost**, in anything (see decision 0014).

**Planned (owner answers, 2026-12-08):**
- **M5:** the kitchen measures `krm` (1 ml), `tsk` (5 ml) and `msk` (15 ml) are added to the volume family.
- **M4 questions:** per-ingredient conversions that the owner sets once ("1 lemon is about 120 g") and named portions ("a wedge is 1/8 lemon", which differs between kitchens). The app never guesses a number.

**Why:** a family check cannot be forgotten, and the cost per base unit is the same everywhere. Refusing to guess keeps the numbers honest, which matters more than convenience.

**Trade-offs:** produce and flour need a manual workaround until the M4 conversions exist, and the known limitation is shown where it affects the numbers.
