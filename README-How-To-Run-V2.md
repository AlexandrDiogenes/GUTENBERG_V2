Archived version: https://doi.org/10.5281/zenodo.25065854

# Book 1 — Empirical Prosody
## README — Gutenberg Poetry Triage

### What This Is
A machine-first triage of Gutenberg poetry by meter, with human review where the machine can't finally decide.

M = Meter. The machine determines the Fujita grade, save two exceptions (below).

### Layer 1 — The Piles
You start with clean piles by meter:

- Iambic_Clean — poems that read as iambic
- Trochaic_Clean — poems that read as trochaic

These are the inputs to 8.5.

### 8.5 — Add Title + Fujita (Fresh)

RUN:
  python enrich_duple.py --meter Trochaic --input output/Trochaic_Clean.jsonl --output output/02B_Trochaic_Fixed.csv
  python enrich_duple.py --meter Iambic --input output/Iambic_Clean.jsonl --output output/02A_Iambic_Fixed.csv

GIVE IT: the iambic + trochaic piles from Layer 1

YOU GET BACK: 2 files
- 02A_Iambic_Fixed.csv — All the iambic poems in Gutenberg.
- 02B_Trochaic_Fixed.csv — All the trochaic poems in Gutenberg.

WHAT IT DID: It added title + Fujita to both piles, fresh.

It re-calculated Fujita for this refined pile, using the stronger assumptions you can now lean on (this pile IS iambic / IS trochaic). It did NOT carry the Gate 1 grade forward.

It goes back to:
- corpus/gutenberg-poetry-v001.ndjson.gz
- cache/pg_catalog.csv
- pronouncing — for real stress lookup

### 8.6 — Manual
8.5 + 8.6 are manual, not auto-kicked-off. You run them when you're ready.

### Fujita — M = Meter

Determined by machine, save two exceptions:

1. Rough ones that turn up require human review, regardless of pct.
2. M5 — machine proposes, human disposes. Machine can only give M5 (raw). Human review required to finally score M5.

Scale — from enrich_duple.py:111:
  def fujita_grade(pct, any_overruled):
      if pct >= 96.0 and not any_overruled: return "M5 (raw)"
      if pct >= 90.0 and not any_overruled: return "M4"
      if pct >= 75.0: return "M3"
      if pct >= 51.0: return "M2"
      if pct >= 35.0: return "M1"
      return "M0"

In plain language:
- M5 (raw) = 96%+ and nothing overruled — machine proposes, human disposes
- M4 = 90%+ and nothing overruled
- M3 = 75%+
- M2 = 51%+
- M1 = 35%+
- M0 = below 35%

pct = percentage — % of lines matching the meter (Gate 1 ratio).

any_overruled = if anything was overruled, you cap at M3, even at 99%. M5 / M4 require not any_overruled.

### MH — Mixed Meter (Compound)

MH = Mixed Meter — Compound. Not a low grade.

A poem that is clean as a compound of 2 meters, but would look like a dog if forced into 1 meter.

From upgrade_all_v4.py:256:
  return f"MH_Compound({mh_pat})", "MH", ...
mh_pat is the pattern — e.g. dactyl + choriamb.

Examples:
- "Bridge of Sighs" — As one meter, at best ~50% (M2). As MH_Compound(dactyl + choriamb), M5 100%.
- "House by the Side of the Road" — Same idea, clean as a compound.

MH is counted in reporting alongside M5-M0:
  grades_order = ("M5", "M4", "M3", "M2", "M1", "M0", "MH")

### Layer 7
Leave as-is. See latest draft.

### What You Now Have — Summary

Pile | Description | Type
02A_Iambic_Fixed.csv | Iambic, title + Fujita, pre-upgrade | Intermediate
02B_Trochaic_Fixed.csv | Trochaic, title + Fujita, pre-upgrade | Intermediate
02A_Iambic_Fixed_Upgraded.csv | Iambic, upgraded | Intermediate
03_AllButIambic_Upgraded.csv | All-but-iambic, upgraded | Intermediate
Iambic.csv | Final iambic — copy of Upgraded | Gold
AllButIambic.csv | Final all-but-iambic — copy of Upgraded | Gold

Gold = reserved for the last two CSVs, the last files to copy from GUTENBERG to GUTENBERG_V2.

Double-check:
- 02A_Iambic_Fixed_Upgraded.csv (6,047,934 bytes) -> Iambic.csv (6,047,934 bytes)
- 03_AllButIambic_Upgraded.csv (1,248,122 bytes) -> AllButIambic.csv (1,248,122 bytes)
