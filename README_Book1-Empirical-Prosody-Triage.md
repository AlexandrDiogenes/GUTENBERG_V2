Archived version: https://doi.org/10.5281/zenodo.25065854
# Book 1 — Empirical Prosody Triage
### How 1,191 Gutenberg poetry books were sorted into meters, in layers

**One sentence:** No single test decides a poem's meter. Each layer narrows the pile, and each later test is only valid because the earlier layers already removed the confounds it would otherwise mistake.

That is why the scripts must be read in date order, not in isolation. A test that looks suspect on raw text is safe here, because it never sees raw text.

---

## 0. The cheat codes — assumptions used at different points

These are not results. They are prior knowledge used to choose defaults, thresholds, and search order. They are listed here so the reader can see where they did work.

1. **~97% iambic.** Burden of proof is on the trochee — it's iambic unless proven otherwise. The duple split defaults to iambic. Trochaic has to clear a higher bar.
2. **~60 known dactylic poems, including modern.** Most dactylics could be hard-coded out. The dactylic peel only had to catch stragglers beyond the known list.
3. **No paeons.** Exhaustive academic proof. Even Greeks and Romans didn't write whole poems in paeons. Paeons are excluded from the search space, not tested for as a live candidate.
4. **Fewer than 5 double-stress triples — Bacchius, Antibacchius, Amphimacer. Probably none.** The Peel 1 check is a near-empty check. Finding 0 is expected, not a bug.
5. **Quadruple meters besides paeons also low or nil.** Same logic. Peel 2 is a near-empty check.
6. **Amphibrachs are the problem child.** With variation, amphibrachs can look like anapest, dactyl, iambic, and other things. They got their own peel + audit, not just a line in the spectrometer.

---

## 1. Layer A — `prosody_sieve.py` (Nov 17, 09:47)
### First cut: regularity → parity → spine

**Input:** `corpus/gutenberg-poetry-v001.ndjson.gz` — 1,191 books, line by line, by `gid`.

**Scanning:**
- Each line → lexical stresses via `pronouncing` (CMUdict)
- Poetic overrides for `o'er, e'er, 'tis, 'twas, heav'n, ev'ry, mem'ry`, etc.
- Hyphenated words split
- Noise dropped: blank, stage directions `[ ... ]` / `( ... )`, Roman numerals, all-caps lines

**Pass 1 — Regularity, 4-line windows:**
- Keep only 4-line blocks where every line is 4–24 syllables
- Shape must be `Uniform` (all lengths within 1) or `Alternating` (line 1 ≈ line 3, line 2 ≈ line 4)
- Anything else: window slides by 1 line, not counted

**Pass 2 — Parity sieve, duple vs non-duple:**
- Count stressed syllables on even positions vs odd positions across the 4-line block
- ≥85% on one parity → `Clean_Duple_Pile`
- Else → `Messy_NonDuple_Pile`

**Pass 3 — Interior spine split, duple only:**
- Looks only at interior of each line (trims 2 syllables off start and end)
- Average spine score ≥ +0.50 → `Iambic_Clean`, ≤ -0.50 → `Trochaic_Clean`
- Near zero / mixed → `Duple_Mixed_Parity_Review`
- No stresses → `Duple_Monosyllable_Review`
- Flags anacrusis-shifted lines

**Outputs — 5 files:**
`Iambic_Clean.jsonl`, `Trochaic_Clean.jsonl`, `Messy_NonDuple_Pile.jsonl`, `Duple_Monosyllable_Review.jsonl`, `Duple_Mixed_Parity_Review.jsonl`

**What this layer does NOT do:** Test any named meter. Only regularity, parity, spine direction.

---

## 2. Layer B — `triage_nonduple.py` (Nov 17, 11:35)
### Triage the messy pile: rescue → remove prose → separate epics → cluster

**Input:** Only `Messy_NonDuple_Pile.jsonl` from Layer A. Nothing else.

**Step 1 — Rescue duple-substituted:**
- If `parity_ratio > 0.54`, even though Pass 2 called it messy, → `Duple_Substituted.jsonl`
- These were probably duple with substitutions. Not true non-duple candidates.
- The 0.54 threshold is only safe here because Pass 2 already pulled out clean duple. On raw text, 0.54 would mean nothing.

**Step 2 — Remove prose / editorial noise:**
- `is_likely_prose()`: avg syllables ≥15 with ≥2 lowercase starts or mid-line periods, or ≥3 lowercase starts with avg ≥13 → `Prose_And_Editorial_Noise.jsonl`

**Step 3 — Separate continuous epics:**
- If `gid` is in known continuous list (`19, 20, 58, 2039...`) **or** has ≥75 low-parity blocks → `Continuous_Epics_Summary.txt`
- These are scored separately later with the 12-line spectrometer. They do not go into poem clusters.

**Step 4 — Cluster what’s left into candidate poems:**
- Group remaining blocks by `gid`, sort by `start_line`
- Blocks within 16 lines join into one cluster
- Per cluster: `gid`, `start_line`, `end_line`, `block_count`, `avg_syllables`, sample lines
- Book title from PG catalog, or from first 3 opening lines if not in catalog
- Nearest poem header found by re-scanning corpus for last heading before cluster start. If none: `(No header detected)` — that string in the final CSV comes from here.

**Outputs:**
`Duple_Substituted.jsonl`, `Prose_And_Editorial_Noise.jsonl`, `Continuous_Epics_Summary.txt`, `NonDuple_Candidate_Poems.jsonl` / `.txt`

---

## 3. Layer C — `rare_meter_spectrometer.py` (Nov 18, 02:12)
### Peels in order: double-stress → quadruples → dactylic → residual

**Input:** `NonDuple_Remaining_For_Triage.jsonl` — what survived A + B. Only multi-stanza clusters (`block_count >= 2`).

**Scoring — Gate 1, strict:**
- Each line → stress symbols, monosyllables become `?`
- Foot-by-foot: a `1` where template wants `0` fails that foot. A `0` where template wants `1` is allowed (overrule).
- Allow anacrusis / catalexis where template says so, with penalty
- Grade: M4 ≥90%, M3 ≥75%, M2 ≥51%, M1 ≥35%, else M0

**Peels:**

- **Peel 1 — Double-stress triples:** Amphimacer `101`, Bacchius `011`, Antibacchius `110`. Only counts if ratio ≥51% **AND** anchor density ≥0.52 **AND** clashes per line ≥0.5. Triple-gated. Cheat Code #4: expect <5, probably 0. **Result: 0 bytes.** That 0 is a result.
- **Peel 2 — Quadruples:** Choriambic `1001`, Ionic Minor `0011`, Ionic Major `1100`, Antispastic `0110`, + all 4 Paeons. Only counts if ratio ≥51% **AND** clashes ≥0.5, or density ≤0.30 for paeons. Cheat Codes #3 + #5: expect near-empty. **Result: 0 bytes.** Also a result.
- **Peel 3 — Dactylic `100`:** Only counts if Dactylic ≥51% **AND** Dactylic > Anapestic. Cheat Code #2: known ~60 already out, this catches stragglers. **Result: small — 9 M3+ candidates in the audit.**
- **Peel 4 — Residual Anapestic Pool:** Everything else falls here. This is a residual, **not** a positive identification. It is "not Peel 1, 2, or 3," not "proven anapestic."

**Outputs in `spectrometer_peels/`:**
`1_DoubleStress_Triple_Candidates.jsonl`, `2_Quadruple_Meter_Candidates.jsonl`, `3_Dactylic_Candidates.jsonl`, `4_Residual_Anapestic_Pool.jsonl`

---

## 4. Layer D — `peel_amphibrachs.py` (Nov 18, 02:25)
### Amphibrachs get their own peel — Cheat Code #6

**Input:** Only `4_Residual_Anapestic_Pool.jsonl` from Layer C.

**Why a separate peel:** Amphibrach `010` with variation can masquerade as anapest, dactyl, iambic. Running this test on raw text would be suspect. Here it's safe because those masquerade partners are already out.

**Test — deliberately strict, two gates:**

1. **Line shape:** Length ≥6 and divisible by 3, first syllable NOT `1`, last syllable must be `0`. Otherwise 0 for that line. Then foot-by-foot `010`, same overrule rule.
2. **Cluster gate:** `amphibrach_ratio >= 0.80` **AND** `low_start_end_rate >= 0.75` (≥75% of lines start low and end low). Only if both pass → `Amphibrachic`, M4 if ≥90%, else M3. Otherwise → stays in Anapestic Pool.

**Outputs:**
`4A_Amphibrachic_Confirmed.jsonl` — **0 bytes.** No cluster cleared both gates in the residual pool.
`4B_Anapestic_Residual.jsonl` — the true residual that goes forward.

> Peel 4A finding 0 does not mean "no amphibrachs in the corpus." It means "no amphibrachs cleared the strict double-gate in the residual pool after Peels 1–3." See Layer E.

---

## 5. Layer E — `audit_amphibrachs_and_dactyls.py` (Nov 18, 02:42)
### Audit, not a new peel

Three checks:

1. **List dactylic M3+ candidates:** Prints the 9 from Peel 3 with gid, block count, header, ratio, sample lines. These are the stragglers beyond the ~60 known.
2. **Benchmark locator:** Searches *all* buckets — `NonDuple_Remaining`, `Duple_Monosyllable_Review`, `Duple_Mixed_Parity_Review`, `Prose_And_Editorial_Noise`, `Iambic_Clean`, `Trochaic_Clean`, `Duple_Substituted` — for known amphibrach benchmarks:
   - `The Old Oaken Bucket` — Samuel Woodworth
   - `Coronach` — Walter Scott
   - If known amphibrachs are not in the residual pool, Peel 4A finding 0 doesn't mean "no amphibrachs" — it means they were already sorted elsewhere by an earlier layer. The audit looks everywhere.
3. **Full-corpus amphibrach check, loosened gates:** Re-runs amphibrach test on all 9,392 clusters in `NonDuple_Remaining_For_Triage`, including single-block clusters, with `amp_ratio >= 0.60` and `edge_rate >= 0.50` (not 0.80 / 0.75). Prints top 15. This is the "did we miss them because the gate was too strict?" check.

---

## 6. Layer F — `spectrometer_12line.py` (Nov 19, 04:04)
### Second opinion: 12-line window, physical-proof gate, Gate 1 / Gate 2

**Input:** Same `NonDuple_Remaining_For_Triage.jsonl`, multi-stanza clusters only. But it does **not** use the 4-line `sample_lines`. It re-streams the corpus and fetches the first 12 lines from `start_line` to `start_line + 12` per cluster. 12 lines is a longer window — a meter has to hold up longer to score.

**Encoding — different from Layer C:**
- Unstressed function words (`a, the, and, of, to, is, my, that...`) forced to `0`
- Monosyllables with one stress → `?`
- OOV words approximated with `?`
- TOC / noise: if ≥50% of lines are ≥75% caps, skip cluster

**Physical proof gate — new idea:**
- Before a meter can be tested, the line must contain proof of that family:
  - Dactylic / Anapestic / Amphibrachic need `00` somewhere
  - Choriambic / Ionics / Double-stress triples need `11` somewhere
- No `00`? Can't be a triple meter with two lows in a foot. No `11`? Can't be a double-stress meter. This *prevents* a meter from being claimed on lines that couldn't possibly contain it.

**Scoring — Gate 1 vs Gate 2:**
- **Gate 1:** strict, no iamb-head rescue
- **Gate 2:** allows iamb head (`01`, `?1`, `0?`, `??` in first 2 syllables) for Anapestic only
- If Gate 1 <51%, final = Gate 1. If Gate 1 ≥51%, final = min(89.9, Gate 2) if Gate 2 > Gate 1. Gate 2 can lift a score, but never to M4. M4 requires Gate 1 ≥90% with no overrule.
- Extra end gates: Anapestic must end high (`1`), Amphibrachic must end low (`0`), Dactylic allows catalexis
- **MH_Compound detector:** If ≥80% of lines share the exact same encoded pattern with `00` or `11` in it, and best meter <90%, label `MH_Compound(pattern)` — a repeated compound, not a clean meter.

**Meters tested (9):** Dactylic, Anapestic, Amphibrachic, Choriambic, Ionic Minor, Ionic Major, Amphimacer, Bacchius, Antibacchius

**Output:** `spectrometer_12line/Ranked_12Line_Candidates.jsonl` — all clusters ranked by final %, with `detected_meter`, `fujita_grade` (M4/M3/M2/M1/M0/MH), `gate1_pct`, `final_pct`, `primary_overruled`, `window_lines`, `encoded_lines`

> Layer C and Layer F are not redundant. C is 4-line sample, foot-ratio, peels in order. F is 12-line window, physical-proof gate, Gate 1/2, MH detector. Two different lenses on the same residual pool.

---

## 7. Layer G — `classify_poems.py` (Nov 20, 07:45)
### Human-in-the-loop: machine-ranked, human-decided

**This is not a batch script.** It's an interactive triage console.

**Input:** `Ranked_12Line_Candidates.jsonl` from Layer F, ranked by final %. It resumes from `Classified_Poems.csv` if it exists, skips already-done `cluster_id`s, appends new rows.

**Per cluster you see:**
- Cluster #, GID, block count, avg syllables
- Auto-sieve: `detected_meter -> fujita_grade (Gate1: % | Final: %)`
- Book, header
- 12 window lines, optionally with `0/1/?` codes `[E]`, or 24 lines `[V]`

**Keys:**
- `[Enter]` Accept Auto
- `[A]` Anapest, `[D]` Dactyl, `[M]` Amphibrach, `[C]` Choriamb, `[R]` Rare_DoubleTriple_Ionic — then prompt for grade: `5, 4, 3, 2, 1, 0, H` or Enter to accept auto grade
- `[U]` Duple, `[N]` Noise_Prose, `[S]` Skipped — all forced to M0
- `[Q]` Quit, saves progress

**Grades — where M5 comes from:**
- Console scale: M5 96-100% (Acat), M4 90-95%, M3 75-89%, M2 51-74%, M1 35-50%, M0 <35%, MH ≥80% Compound
- The auto spectrometer never outputs M5. Its top is M4. **M5 only exists because you can assign it here.** Same for some MH. A row that says M5 is a human judgment, not a machine score.

**Output:** `Classified_Poems.csv` — one row per cluster: `meter_label`, `fujita_grade`, `gate1_pct`, `final_pct`, `gid`, `poem_header`, `book_info`, `start_line`, `end_line`, `block_count`, `avg_syllables`, `first_line`

> `Classified_Poems.csv` is not machine output. `gate1_pct` / `final_pct` are machine scores. `meter_label` / `fujita_grade` are human decisions, sometimes overriding the machine. You can't re-derive the human decision from the machine scores alone.

---

## 8. Layer H — `clean_classified_csv.py` (Nov 20, 02:52)
### Clean the human CSV — does NOT re-score

**Pass 1 — Fix, backfill, fingerprint:**
- **Manual fix #873:** `cluster_id == 873` forced to `Dactylic (M3)`. Hard-coded. One of ~25 by-hand corrections of ambiguous poems, pinned in code so it doesn't get lost.
- **Backfill legacy rows:** Missing `gate1_pct` / `final_pct` / `fujita_grade` pulled from `Ranked_12Line_Candidates.jsonl`. If still missing: Duple / Noise / Skipped → M0, else spectrometer grade, else M2.
- **Fingerprint:** Normalize lines, take lines 2–4 (not line 1) and join them. Line 1 is often a header / anthology-boundary artifact. Lines 2–4 are the poem's body.
- **Onset flier:** If line 1's word count differs from median of rest by ≥3 words → `has_onset_flier = Yes`. Anthology-boundary flier flag.

**Pass 2 — Separate Skipped into Duplicate vs Undecided:**
- `Skipped` + fingerprint matches a graded poem elsewhere → relabel `Duplicate_Reprint`, inherit that poem's grade. It wasn't undecided — it was a reprint skipped because the original was already classified.
- Graded row + fingerprint already seen → relabel *this* one `Duplicate_Reprint` (second occurrence).
- `reprint_count` = total occurrences of that fingerprint.
- True `Skipped` that remain are genuinely undecided, not duplicates.

**Outputs:**
- `Classified_Poems_Clean.csv` — same rows as Layer G, plus `has_onset_flier`, `reprint_count`, with `Duplicate_Reprint` separated, #873 fixed, legacy grades backfilled
- `Book1_Prosody_Summary.md` — Meter × Grade matrix

---

## 9. Later repair — `upgrade_all_v4.py` (v4)

v4 is a repair + re-score on top of Layers A–H, not a replacement for them. It re-reads the clean CSV + ranked output, re-scores with the v4 rules (clash/anchor gates, MH patterns, iambic re-check, dactylic/anapestic ambiguity), and writes `Classified_Poems_Clean_v4.csv` + `FINAL_Empirical_Prosody_Book1.csv`.

Read v4's header comment for its own rules. Do not read v4 backwards into Layers A–H — v4's thresholds were chosen *because* Layers A–H had already narrowed the pile.

---

## 10. Later work not covered here

- `spectrometer_12line_3G.py` (today's version) — 3rd generation 12-line spectrometer
- `rank_morph_rules.py`, `sift_known_titles.py`, `clean_benchmark_hits.py`, `print_epics.py`, `check_epics_file.py`, `peek_triage.py`, `scan_epics_12line.py`, `count_14line_candidates.py`, `peek_trochaic.py`, `check_trochaic_sonnets.py`, `audit_iambic_fujita.py` — Nov 20–21 audits / epic / trochaic checks

Those are not in this README yet because they were not pasted in this session. Add them as appendices when ready, in date order, same format: input → test → output → what it does NOT do.

---

## How to read the outputs — 0 is a result

- `1_DoubleStress_Triple_Candidates.jsonl` = 0 bytes → expected, Cheat Code #4
- `2_Quadruple_Meter_Candidates.jsonl` = 0 bytes → expected, Cheat Codes #3 + #5
- `4A_Amphibrachic_Confirmed.jsonl` = 0 bytes → no cluster cleared the strict double-gate in the residual pool, see Layer E
- `4_Residual_Anapestic_Pool.jsonl` is **not** "these are anapests." It's "these survived Peels 1–3."
- `Classified_Poems_Clean.csv` is **not** machine output. It's machine-ranked, human-decided, then cleaned.
