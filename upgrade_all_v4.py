"""
upgrade_all_v4.py — B) Unified final pass

Fixes vs v3:
- 11 Clean rows are column-shifted: gid/poem_header/book_info blank in source,
  so start_line/end_line/block_count/avg_syllables slid 3 columns left.
  Detected by: poem_header is all digits AND start_line looks like avg (has '.').
  Recovered by: true_start = int(shifted gid), lookup (gid,poem_header,book_info)
  from 03/02A inputs by start_line. If not found, row is kept as orphan, printed.
- All v3 fixes kept: 2 AS specials appended, 1,465 pile-dups -> Duplicate_Reprint,
  Clean join by (gid,start_line), first occurrence only.
"""

import csv
import gzip
import io
import json
import re
from collections import Counter
from itertools import islice
from pathlib import Path

try:
    import pronouncing
except ImportError:
    raise ImportError("Please install pronouncing: pip install pronouncing")

BASE = Path(__file__).resolve().parent
CORPUS_GZ = BASE / "corpus" / "gutenberg-poetry-v001.ndjson.gz"
IN_03 = BASE / "output" / "03_AllButIambic.csv"
IN_02A = BASE / "output" / "02A_Iambic_Fixed.csv"
CLEAN = BASE / "output" / "Classified_Poems_Clean.csv"
OUT_03 = BASE / "output" / "03_AllButIambic_Upgraded.csv"
OUT_02A = BASE / "output" / "02A_Iambic_Fixed_Upgraded.csv"

OUT_HEADERS = (
    "cluster_id", "meter_label", "fujita_grade", "gate1_pct", "final_pct",
    "has_onset_flier", "reprint_count", "gid", "poem_header", "book_info",
    "start_line", "end_line", "block_count", "avg_syllables", "first_line",
    "fujita_gate1_provisional",
)

WORD_RE = re.compile(r"[A-Za-z']+")
NORM_RE = re.compile(r"[^a-z0-9]+")
STRESS_CACHE = {}

UNSTRESSED_FUNC_WORDS = frozenset((
    "a", "an", "the", "and", "or", "but", "nor", "for", "yet", "so",
    "of", "to", "in", "on", "at", "by", "with", "from", "as", "into",
    "is", "am", "are", "was", "were", "be", "been", "being",
    "has", "have", "had", "do", "does", "did", "shall", "will", "would",
    "can", "could", "may", "might", "must", "should",
    "my", "thy", "his", "her", "its", "our", "your", "their",
    "that", "which", "who", "whom", "whose", "than", "if", "though",
))

def word_stress_pattern(word):
    w = word.lower().strip("'")
    if not w:
        return ""
    if w in STRESS_CACHE:
        return STRESS_CACHE.get(w)
    if w in UNSTRESSED_FUNC_WORDS:
        STRESS_CACHE.update({w: "0"})
        return "0"
    phones_list = pronouncing.phones_for_word(w)
    if not phones_list:
        vowels = re.findall(r"[aeiouy]+", w)
        if len(vowels) <= 1:
            STRESS_CACHE.update({w: "?"})
            return "?"
        approx = "?" * len(vowels)
        STRESS_CACHE.update({w: approx})
        return approx
    first_phones = next(iter(phones_list))
    raw_stresses = pronouncing.stresses(first_phones)
    if len(raw_stresses) == 1:
        STRESS_CACHE.update({w: "?"})
        return "?"
    cleaned = "".join("1" if ch == "1" else "0" for ch in raw_stresses)
    STRESS_CACHE.update({w: cleaned})
    return cleaned

def encode_line(text):
    words = WORD_RE.findall(text)
    if not words:
        return "", ()
    patterns = []
    for w in words:
        pat = word_stress_pattern(w)
        if pat:
            patterns.append(pat)
    return "".join(patterns), tuple(patterns)

def has_physical_proof(line_str, proof_type):
    if proof_type == "00":
        return "00" in line_str
    if proof_type == "11":
        return "11" in line_str
    return True

def match_template(line_str, unit, proof_type, allow_iamb_head=False,
                   allow_catalexis=False, require_high_end=False,
                   require_low_end=False):
    n = len(line_str)
    ulen = len(unit)
    if n < ulen:
        return False, 0, True
    if not has_physical_proof(line_str, proof_type):
        return False, 0, True
    if require_high_end and line_str.endswith("0"):
        return False, 0, True
    if require_low_end and line_str.endswith("1"):
        return False, 0, True

    def check_core(sub):
        if not sub:
            return True, 0, False
        overruled = 0
        feet = 0
        idx = 0
        slen = len(sub)
        while idx < slen:
            rem = slen - idx
            if rem < ulen:
                if allow_catalexis:
                    tail_unit = "".join(islice(unit, rem))
                    for ch_s, ch_u in zip(islice(sub, idx, slen), tail_unit):
                        if ch_s == "1" and ch_u == "0":
                            return False, 0, True
                    feet += 1
                    break
                else:
                    return False, 0, True
            chunk = "".join(islice(sub, idx, idx + ulen))
            for ch_s, ch_u in zip(chunk, unit):
                if ch_s == "1" and ch_u == "0":
                    return False, 0, True
                if ch_s == "0" and ch_u == "1":
                    overruled += 1
            feet += 1
            idx += ulen
        return True, feet, (overruled > 0)

    ok0, feet0, ov0 = check_core(line_str)
    if ok0:
        return True, feet0, ov0
    if allow_iamb_head and n >= 2 + ulen:
        head2 = "".join(islice(line_str, 2))
        if head2 in ("01", "?1", "0?", "??"):
            rest = "".join(islice(line_str, 2, n))
            ok_h, feet_h, ov_h = check_core(rest)
            if ok_h:
                return True, feet_h + 1, ov_h
    return False, 0, True

def score_meter_window(encoded_lines, meter_name, unit, proof_type,
                       allow_iamb_head=False, allow_catalexis=False,
                       require_high_end=False, require_low_end=False):
    total_lines = len(encoded_lines)
    if total_lines == 0:
        return 0.0, 0.0, True
    g1_hits = 0
    g2_hits = 0
    any_primary_overruled = False
    if meter_name == "Amphibrachic":
        low_ends = sum(1 for s in encoded_lines if s.endswith("0"))
        if (low_ends / total_lines) < 0.80:
            return 0.0, 0.0, True
    for s in encoded_lines:
        ok1, _, ov1 = match_template(
            s, unit, proof_type, allow_iamb_head=False,
            allow_catalexis=allow_catalexis,
            require_high_end=require_high_end, require_low_end=require_low_end,
        )
        if ok1:
            g1_hits += 1
            g2_hits += 1
            if ov1:
                any_primary_overruled = True
        elif allow_iamb_head:
            ok2, _, ov2 = match_template(
                s, unit, proof_type, allow_iamb_head=True,
                allow_catalexis=allow_catalexis,
                require_high_end=require_high_end, require_low_end=require_low_end,
            )
            if ok2:
                g2_hits += 1
                if ov2:
                    any_primary_overruled = True
    g1_pct = (g1_hits / total_lines) * 100.0
    g2_pct = (g2_hits / total_lines) * 100.0
    if g1_pct < 51.0:
        final_pct = g1_pct
    else:
        final_pct = min(89.9, g2_pct) if g2_pct > g1_pct else g1_pct
    return g1_pct, final_pct, any_primary_overruled

def detect_mh_compound(encoded_lines):
    total = len(encoded_lines)
    if total < 6:
        return False, 0.0, ""
    counts = Counter(encoded_lines)
    top_pat, top_cnt = counts.most_common(1).pop(0)
    pct = (top_cnt / total) * 100.0
    if pct >= 80.0 and len(top_pat) >= 5 and ("00" in top_pat or "11" in top_pat):
        return True, pct, top_pat
    return False, pct, top_pat

def assign_fujita_grade(g1_pct, final_pct, overruled):
    if g1_pct >= 90.0 and not overruled:
        return "M4"
    if final_pct >= 75.0:
        return "M3"
    if final_pct >= 51.0:
        return "M2"
    if final_pct >= 35.0:
        return "M1"
    return "M0"

METERS = (
    ("Dactylic", "100", "00", False, True, False, False),
    ("Anapestic", "001", "00", True, False, True, False),
    ("Amphibrachic", "010", "00", False, False, False, True),
    ("Choriambic", "1001", "11", False, False, False, False),
    ("Ionic_Minor", "0011", "11", False, False, False, False),
    ("Ionic_Major", "1100", "11", False, False, False, False),
    ("Amphimacer", "101", "11", False, False, False, False),
    ("Bacchius", "011", "11", False, False, False, False),
    ("Antibacchius", "110", "11", False, False, False, False),
    ("Iambic", "01", "00", False, False, False, False),
    ("Trochaic", "10", "11", False, False, False, False),
)

def score_window(lines_12):
    encoded = []
    for ln in lines_12:
        code, _ = encode_line(ln)
        if len(code) >= 3:
            encoded.append(code)
    if len(encoded) < 4:
        return "Unclassified", "M0", 0.0, 0.0
    is_mh, mh_pct, mh_pat = detect_mh_compound(encoded)
    best_meter = "Unclassified"
    best_g1 = 0.0
    best_final = 0.0
    best_ov = True
    for m_name, unit, proof, iamb_h, cat, hi_e, lo_e in METERS:
        g1, fin, ov = score_meter_window(encoded, m_name, unit, proof, iamb_h, cat, hi_e, lo_e)
        if fin > best_final or (fin == best_final and g1 > best_g1):
            best_meter = m_name
            best_g1 = g1
            best_final = fin
            best_ov = ov
    if is_mh and best_final < 90.0:
        return f"MH_Compound({mh_pat})", "MH", round(best_g1, 1), round(mh_pct, 1)
    grade = assign_fujita_grade(best_g1, best_final, best_ov)
    return best_meter, grade, round(best_g1, 1), round(best_final, 1)

def normalize_text(txt):
    return NORM_RE.sub(" ", str(txt).lower()).strip()

def poem_fingerprint(win_lines, fallback_first):
    clean_lines = tuple(normalize_text(ln) for ln in win_lines if len(normalize_text(ln)) >= 8)
    if len(clean_lines) >= 3:
        body = tuple(islice(clean_lines, 1, 4))
        return " | ".join(body)
    if clean_lines:
        return " | ".join(clean_lines)
    return normalize_text(fallback_first)

def detect_onset_flier(win_lines):
    if len(win_lines) < 4:
        return False
    lens = tuple(len(ln.split()) for ln in win_lines if ln.strip())
    if len(lens) < 4:
        return False
    first_len = next(iter(lens))
    rest = sorted(islice(lens, 1, len(lens)))
    med = next(islice(rest, len(rest) // 2, len(rest) // 2 + 1))
    return abs(first_len - med) >= 3

def is_toc_or_noise(lines):
    if not lines:
        return True
    caps_lines = 0
    for ln in lines:
        letters = tuple(ch for ch in ln if ch.isalpha())
        if len(letters) >= 6:
            upper_count = sum(1 for ch in letters if ch.isupper())
            if upper_count / len(letters) > 0.75:
                caps_lines += 1
    return (caps_lines / len(lines)) >= 0.5

def to_int(x, default=0):
    try:
        return int(float(str(x).strip()))
    except (ValueError, TypeError):
        return default

def load_clean_raw():
    rows = []
    if not CLEAN.exists():
        print(f"WARNING: Clean not found at {CLEAN}")
        return rows
    with CLEAN.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    print(f"Loaded Clean raw: {len(rows)} rows")
    return rows

def fix_shifted_clean(clean_rows, start_to_input):
    """
    Returns (clean_map, unkeyed, orphans).
    Shifted rows: gid/poem_header/book_info blank in source, so
    gid field holds true start_line, poem_header holds true end_line,
    book_info holds true block_count, start_line holds true avg_syllables.
    Detect: poem_header is all digits AND start_line contains '.' (avg).
    Recover gid/header/book from inputs by true start_line.
    """
    clean_map = {}
    unkeyed = []
    orphans = []
    fixed = 0
    for row in clean_rows:
        gid_raw = str(row.get("gid", "")).strip()
        start_raw = str(row.get("start_line", "")).strip()
        header_raw = str(row.get("poem_header", "")).strip()
        # Unkeyed specials: AS_MH_001/002 — no start at all
        if not gid_raw and not start_raw:
            unkeyed.append(row)
            continue
        is_shifted = bool(header_raw and header_raw.isdigit() and "." in start_raw)
        if is_shifted:
            true_start = to_int(gid_raw)
            true_end = to_int(header_raw)
            true_block = str(row.get("book_info", "")).strip()
            true_avg = start_raw
            src = start_to_input.get(true_start)
            if src is None:
                print(f"  SHIFTED but no input match: cluster={row.get('cluster_id','')} true_start={true_start} first={row.get('first_line','')[:50]}")
                orphans.append(row)
                continue
            fixed_row = dict(row)
            fixed_row.update({
                "gid": src["gid"],
                "poem_header": src["poem_header"],
                "book_info": src["book_info"],
                "start_line": str(true_start),
                "end_line": str(true_end),
                "block_count": true_block,
                "avg_syllables": true_avg,
            })
            print(f"  FIXED shifted: cluster={row.get('cluster_id','')} true gid={src['gid']} start={true_start} header={src['poem_header'][:40]}")
            fixed += 1
            clean_map[(src["gid"], str(true_start))] = fixed_row
            continue
        # Normal row
        if gid_raw and start_raw:
            clean_map[(gid_raw, start_raw)] = row
        else:
            unkeyed.append(row)
    print(f"Clean: {len(clean_map)} joinable (incl. {fixed} fixed shifted) + {len(unkeyed)} unkeyed + {len(orphans)} orphans")
    return clean_map, unkeyed, orphans

def load_03():
    rows = []
    with IN_03.open("r", encoding="utf-8-sig", newline="") as f:
        lines = f.readlines()
    data_lines = [ln for ln in lines if not ln.lstrip().startswith("#")]
    reader = csv.DictReader(io.StringIO("".join(data_lines)))
    print(f"03 fieldnames: {reader.fieldnames}")
    for r in reader:
        rows.append({
            "gid": str(r.get("gid", "")).strip(),
            "start_line": to_int(r.get("start_line")),
            "end_line": to_int(r.get("end_line")),
            "poem_header": str(r.get("title", "")).strip(),
            "book_info": str(r.get("source_pile", "")).strip(),
            "block_count": str(r.get("block_count", "")).strip(),
            "avg_syllables": str(r.get("avg_syllables", "")).strip(),
            "first_line": str(r.get("first_line", "")).strip(),
            "fujita_gate1_provisional": str(r.get("fujita", "")).strip(),
            "gate1_meter": str(r.get("gate1_best_meter", "")).strip(),
        })
    return rows

def load_02a():
    rows = []
    with IN_02A.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        print(f"02A fieldnames: {reader.fieldnames}")
        for r in reader:
            rows.append({
                "gid": str(r.get("gid", "")).strip(),
                "start_line": to_int(r.get("start_line")),
                "end_line": to_int(r.get("end_line")),
                "poem_header": str(r.get("title", "")).strip(),
                "book_info": str(r.get("book_info", "")).strip(),
                "block_count": str(r.get("block_count", "")).strip(),
                "avg_syllables": str(r.get("avg_syllables", "")).strip(),
                "first_line": str(r.get("first_line", "")).strip(),
                "fujita_gate1_provisional": str(r.get("gate1_fujita", "")).strip(),
                "gate1_meter": str(r.get("meter", "")).strip(),
            })
    return rows

def main():
    for p in (IN_03, IN_02A):
        if not p.exists():
            print(f"Missing input: {p}")
            return
    if not CORPUS_GZ.exists():
        print(f"Missing corpus: {CORPUS_GZ}")
        return

    clean_raw = load_clean_raw()
    all_inputs = [(load_03(), OUT_03, "03"), (load_02a(), OUT_02A, "02A")]

    # Lookup for shifted-Clean repair: true_start_line -> input row
    start_to_input = {}
    for rows, _out, _tag in all_inputs:
        print(f"{_tag}: {len(rows)} normalized rows")
        for row in rows:
            if row["start_line"] > 0 and row["start_line"] not in start_to_input:
                start_to_input[row["start_line"]] = row
    print(f"Start-line lookup built: {len(start_to_input)} unique starts")

    clean_map, clean_unkeyed, clean_orphans = fix_shifted_clean(clean_raw, start_to_input)

    jobs = []
    line_targets = {}
    for file_idx, (rows, _out, _tag) in enumerate(all_inputs):
        for row in rows:
            start = row["start_line"]
            end = row["end_line"]
            if start <= 0:
                continue
            win_end = min(end, start + 12) if end > start else start + 12
            job_idx = len(jobs)
            jobs.append((file_idx, row, start, win_end))
            for idx in range(start, win_end):
                line_targets.setdefault(idx, []).append(job_idx)

    print(f"Total jobs: {len(jobs)} | Unique corpus lines needed: {len(line_targets)}")
    fetched = {i: [] for i in range(len(jobs))}
    max_needed = max(line_targets.keys()) if line_targets else 0

    print("Streaming corpus once...")
    with gzip.open(CORPUS_GZ, "rt", encoding="utf-8", errors="replace") as gz:
        for line_idx, raw in enumerate(gz, 1):
            if line_idx > max_needed:
                break
            cids = line_targets.get(line_idx)
            if not cids:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            txt = str(obj.get("s", "")).strip()
            if not txt:
                continue
            for job_idx in cids:
                fetched[job_idx].append(txt)

    out_by_file = {0: [], 1: []}
    clean_hits = 0
    pile_dup_count = 0
    first_by_key = {}
    for job_idx, (file_idx, row, start, win_end) in enumerate(jobs):
        key = (row["gid"], str(start))
        gate1_prov = row["fujita_gate1_provisional"]
        win_lines = fetched[job_idx]
        fp = poem_fingerprint(win_lines if win_lines else (row["first_line"],), row["first_line"])

        if key in first_by_key:
            pile_dup_count += 1
            first_row = first_by_key[key]
            out_by_file[file_idx].append({
                "cluster_id": "",
                "meter_label": "Duplicate_Reprint",
                "fujita_grade": first_row.get("fujita_grade", ""),
                "gate1_pct": first_row.get("gate1_pct", ""),
                "final_pct": first_row.get("final_pct", ""),
                "has_onset_flier": first_row.get("has_onset_flier", "No"),
                "reprint_count": first_row.get("reprint_count", 1),
                "gid": row["gid"],
                "poem_header": row["poem_header"],
                "book_info": row["book_info"],
                "start_line": start,
                "end_line": row["end_line"],
                "block_count": row["block_count"],
                "avg_syllables": row["avg_syllables"],
                "first_line": row["first_line"] or next(iter(win_lines), ""),
                "fujita_gate1_provisional": gate1_prov,
                "_fp": fp,
                "_is_clean": False,
                "_is_pile_dup": True,
                "_dup_of": key,
            })
            continue

        if key in clean_map:
            c = clean_map[key]
            clean_hits += 1
            new_row = {
                "cluster_id": c.get("cluster_id", ""),
                "meter_label": c.get("meter_label", ""),
                "fujita_grade": c.get("fujita_grade", ""),
                "gate1_pct": c.get("gate1_pct", ""),
                "final_pct": c.get("final_pct", ""),
                "has_onset_flier": c.get("has_onset_flier", ""),
                "reprint_count": c.get("reprint_count", ""),
                "gid": row["gid"],
                "poem_header": row["poem_header"] or c.get("poem_header", ""),
                "book_info": row["book_info"] or c.get("book_info", ""),
                "start_line": start,
                "end_line": row["end_line"],
                "block_count": row["block_count"] or c.get("block_count", ""),
                "avg_syllables": row["avg_syllables"] or c.get("avg_syllables", ""),
                "first_line": row["first_line"] or c.get("first_line", ""),
                "fujita_gate1_provisional": gate1_prov,
                "_fp": fp,
                "_is_clean": True,
                "_is_pile_dup": False,
            }
            out_by_file[file_idx].append(new_row)
            first_by_key[key] = new_row
            continue

        if is_toc_or_noise(win_lines):
            meter, grade, g1, fin = "Noise_Prose", "M0", 0.0, 0.0
        else:
            meter, grade, g1, fin = score_window(win_lines)
        flier = detect_onset_flier(win_lines)
        new_row = {
            "cluster_id": "",
            "meter_label": meter,
            "fujita_grade": grade,
            "gate1_pct": g1,
            "final_pct": fin,
            "has_onset_flier": "Yes" if flier else "No",
            "reprint_count": 1,
            "gid": row["gid"],
            "poem_header": row["poem_header"],
            "book_info": row["book_info"],
            "start_line": start,
            "end_line": row["end_line"],
            "block_count": row["block_count"],
            "avg_syllables": row["avg_syllables"],
            "first_line": next(iter(win_lines), row["first_line"]),
            "fujita_gate1_provisional": gate1_prov,
            "_fp": fp,
            "_is_clean": False,
            "_is_pile_dup": False,
        }
        out_by_file[file_idx].append(new_row)
        first_by_key[key] = new_row

    print(f"Clean authoritative hits (first occurrences only): {clean_hits}")
    print(f"Pile-duplicate listings (Duplicate_Reprint, grade copied): {pile_dup_count}")

    for file_idx in (0, 1):
        rows = out_by_file[file_idx]
        fp_totals = Counter(
            r.get("_fp") for r in rows
            if r.get("_fp") and not r.get("_is_pile_dup") and not r.get("_is_clean")
        )
        seen_unique = set()
        graded_fps = {}
        for r in rows:
            if r.get("_is_pile_dup") or r.get("_is_clean"):
                continue
            fp = r.get("_fp", "")
            m = r.get("meter_label", "")
            if m not in ("Skipped", "Noise_Prose") and fp:
                if fp not in graded_fps:
                    graded_fps[fp] = (m, r.get("fujita_grade", ""))
        for r in rows:
            if r.get("_is_pile_dup") or r.get("_is_clean"):
                continue
            fp = r.get("_fp", "")
            m = r.get("meter_label", "")
            if m == "Skipped" and fp in graded_fps:
                orig_m, orig_g = graded_fps[fp]
                r.update({"meter_label": "Duplicate_Reprint", "fujita_grade": orig_g})
            elif m not in ("Skipped", "Noise_Prose", "Duplicate_Reprint") and fp:
                if fp in seen_unique:
                    r.update({"meter_label": "Duplicate_Reprint"})
                else:
                    seen_unique.add(fp)
            r.update({"reprint_count": fp_totals.get(fp, 1) if fp else 1})
        for r in rows:
            if r.get("_is_pile_dup"):
                first = first_by_key.get(r.get("_dup_of"))
                if first is not None:
                    r.update({"reprint_count": first.get("reprint_count", 1)})

    for c in clean_unkeyed:
        out_by_file[0].append({
            "cluster_id": c.get("cluster_id", ""),
            "meter_label": c.get("meter_label", ""),
            "fujita_grade": c.get("fujita_grade", ""),
            "gate1_pct": c.get("gate1_pct", ""),
            "final_pct": c.get("final_pct", ""),
            "has_onset_flier": c.get("has_onset_flier", ""),
            "reprint_count": c.get("reprint_count", "1"),
            "gid": c.get("gid", ""),
            "poem_header": c.get("poem_header", ""),
            "book_info": c.get("book_info", ""),
            "start_line": "",
            "end_line": "",
            "block_count": c.get("block_count", ""),
            "avg_syllables": c.get("avg_syllables", ""),
            "first_line": c.get("first_line", ""),
            "fujita_gate1_provisional": "",
            "_fp": "",
            "_is_clean": True,
            "_is_pile_dup": False,
        })
    print(f"Appended {len(clean_unkeyed)} unkeyed Clean specials to 03")

    for file_idx, (_rows, out_path, tag) in enumerate(all_inputs):
        with out_path.open("w", encoding="utf-8", newline="") as wf:
            writer = csv.DictWriter(wf, fieldnames=OUT_HEADERS, extrasaction="ignore")
            writer.writeheader()
            for r in out_by_file[file_idx]:
                writer.writerow({k: r.get(k, "") for k in OUT_HEADERS})
        print(f"Wrote {out_path} — {len(out_by_file[file_idx])} rows")

    for file_idx, (_rows, out_path, tag) in enumerate(all_inputs):
        grades = Counter(r.get("fujita_grade") for r in out_by_file[file_idx])
        meters = Counter(r.get("meter_label") for r in out_by_file[file_idx])
        print(f"\n[{tag}] Fujita: {dict(grades)}")
        print(f"[{tag}] Meters: {dict(meters)}")

if __name__ == "__main__":
    main()