import gzip
import json
import os
import re
from collections import Counter
from itertools import islice

try:
    import pronouncing
except ImportError:
    raise ImportError("Please install pronouncing: pip install pronouncing")

CORPUS_GZ = str(Path(__file__).resolve().parent / "corpus" / "gutenberg-poetry-v001.ndjson.gz")
INPUT_JSONL = str(Path(__file__).resolve().parent / "output" / "NonDuple_Remaining_For_Triage.jsonl")
OUT_DIR = str(Path(__file__).resolve().parent / "output" / "spectrometer_12line")

WORD_RE = re.compile(r"[A-Za-z']+")
STRESS_CACHE = {}

UNSTRESSED_FUNC_WORDS = frozenset((
    "a", "an", "the", "and", "or", "but", "nor", "for", "yet", "so",
    "of", "to", "in", "on", "at", "by", "with", "from", "as", "into",
    "is", "am", "are", "was", "were", "be", "been", "being",
    "has", "have", "had", "do", "does", "did", "shall", "will", "would",
    "can", "could", "may", "might", "must", "should",
    "my", "thy", "his", "her", "its", "our", "your", "their",
    "that", "which", "who", "whom", "whose", "than", "if", "though"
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


def has_physical_proof(line_str, proof_type):
    if proof_type == "00":
        return "00" in line_str
    if proof_type == "11":
        return "11" in line_str
    return True


def match_template(line_str, unit, proof_type, allow_iamb_head=False, allow_catalexis=False, require_high_end=False, require_low_end=False):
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
def score_meter_window(encoded_lines, meter_name, unit, proof_type, allow_iamb_head=False, allow_catalexis=False, require_high_end=False, require_low_end=False):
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
            s, unit, proof_type,
            allow_iamb_head=False,
            allow_catalexis=allow_catalexis,
            require_high_end=require_high_end,
            require_low_end=require_low_end
        )
        if ok1:
            g1_hits += 1
            g2_hits += 1
            if ov1:
                any_primary_overruled = True
        elif allow_iamb_head:
            ok2, _, ov2 = match_template(
                s, unit, proof_type,
                allow_iamb_head=True,
                allow_catalexis=allow_catalexis,
                require_high_end=require_high_end,
                require_low_end=require_low_end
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


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    clusters = []
    line_targets = {}

    with open(INPUT_JSONL, "r", encoding="utf-8") as f:
        for raw in f:
            rec = json.loads(raw)
            if rec.get("block_count", 0) >= 2:
                cid = rec.get("cluster_id")
                s_line = rec.get("start_line")
                e_line = rec.get("end_line")
                win_end = min(e_line, s_line + 12)
                clusters.append(rec)
                for idx in range(s_line, win_end):
                    bucket = line_targets.get(idx)
                    if bucket is None:
                        line_targets.update({idx: [cid]})
                    else:
                        bucket.append(cid)

    print(f"Loaded {len(clusters)} multi-stanza clusters. Streaming corpus once...")
    fetched = {}
    max_needed = max(line_targets.keys()) if line_targets else 0

    with gzip.open(CORPUS_GZ, "rt", encoding="utf-8") as gz:
        for line_idx, raw in enumerate(gz, 1):
            if line_idx > max_needed:
                break
            cids = line_targets.get(line_idx)
            if cids:
                obj = json.loads(raw)
                txt = obj.get("s", "").strip()
                if txt:
                    for cid in cids:
                        lst = fetched.get(cid)
                        if lst is None:
                            fetched.update({cid: [txt]})
                        else:
                            lst.append(txt)

    meters = (
        ("Dactylic", "100", "00", False, True, False, False),
        ("Anapestic", "001", "00", True, False, True, False),
        ("Amphibrachic", "010", "00", False, False, False, True),
        ("Choriambic", "1001", "11", False, False, False, False),
        ("Ionic_Minor", "0011", "11", False, False, False, False),
        ("Ionic_Major", "1100", "11", False, False, False, False),
        ("Amphimacer", "101", "11", False, False, False, False),
        ("Bacchius", "011", "11", False, False, False, False),
        ("Antibacchius", "110", "11", False, False, False, False),
    )

    results = []
    toc_skipped = 0

    for rec in clusters:
        cid = rec.get("cluster_id")
        lines = fetched.get(cid, ())
        if is_toc_or_noise(lines):
            toc_skipped += 1
            continue

        encoded = []
        for ln in lines:
            code, _ = encode_line(ln)
            if len(code) >= 3:
                encoded.append(code)

        if len(encoded) < 4:
            continue

        is_mh, mh_pct, mh_pat = detect_mh_compound(encoded)
        best_meter = "Unclassified"
        best_g1 = 0.0
        best_final = 0.0
        best_ov = True

        for m_name, unit, proof, iamb_h, cat, hi_e, lo_e in meters:
            g1, fin, ov = score_meter_window(encoded, m_name, unit, proof, iamb_h, cat, hi_e, lo_e)
            if fin > best_final or (fin == best_final and g1 > best_g1):
                best_meter = m_name
                best_g1 = g1
                best_final = fin
                best_ov = ov

        if is_mh and best_final < 90.0:
            grade = "MH"
            best_meter = f"MH_Compound({mh_pat})"
            best_final = mh_pct
        else:
            grade = assign_fujita_grade(best_g1, best_final, best_ov)

        out_rec = dict(rec)
        out_rec.update({
            "window_lines": lines,
            "encoded_lines": encoded,
            "detected_meter": best_meter,
            "fujita_grade": grade,
            "gate1_pct": round(best_g1, 1),
            "final_pct": round(best_final, 1),
            "primary_overruled": best_ov,
        })
        results.append(out_rec)

    results.sort(key=lambda r: (r.get("final_pct", 0.0), r.get("gate1_pct", 0.0)), reverse=True)

    summary_counts = Counter(r.get("fujita_grade") for r in results)
    meter_counts = Counter(r.get("detected_meter") for r in results if r.get("fujita_grade") in ("M4", "M3", "M2", "MH"))

    all_out = os.path.join(OUT_DIR, "Ranked_12Line_Candidates.jsonl")
    with open(all_out, "w", encoding="utf-8") as wf:
        for r in results:
            wf.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\nDone. Skipped {toc_skipped} TOC/ALL-CAPS blocks.")
    print("Fujita Grade Distribution:", dict(summary_counts))
    print("M2–M4 / MH Meter Breakdown:", dict(meter_counts))
    print(f"Saved full ranked queue to: {all_out}")


if __name__ == "__main__":
    main()
