import csv
import json
import re
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path

RAW_CSV = Path(__file__).resolve().parent / "output" / "Classified_Poems.csv"
RANKED_FILE = Path(__file__).resolve().parent / "output" / "spectrometer_12line" / "Ranked_12Line_Candidates.jsonl"
CLEAN_CSV = Path(__file__).resolve().parent / "output" / "Classified_Poems_Clean.csv"
SUMMARY_MD = Path(__file__).resolve().parent / "output" / "Book1_Prosody_Summary.md"

OUT_HEADERS = (
    "cluster_id", "meter_label", "fujita_grade", "gate1_pct", "final_pct",
    "has_onset_flier", "reprint_count", "gid", "poem_header", "book_info",
    "start_line", "end_line", "block_count", "avg_syllables", "first_line"
)

NORM_RE = re.compile(r"[^a-z0-9]+")


def normalize_text(txt):
    return NORM_RE.sub(" ", str(txt).lower()).strip()


def poem_fingerprint(win_lines, fallback_first):
    clean_lines = tuple(normalize_text(ln) for ln in win_lines if len(normalize_text(ln)) >= 8)
    if len(clean_lines) >= 3:
        # Use lines 2..4 so a Line 1 anthology boundary flier never hides a duplicate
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


def main():
    if not RAW_CSV.exists():
        print("Missing Classified_Poems.csv")
        return

    ranked_map = {}
    if RANKED_FILE.exists():
        with RANKED_FILE.open("r", encoding="utf-8") as rf:
            for line in rf:
                if line.strip():
                    rec = json.loads(line)
                    ranked_map.update({int(rec.get("cluster_id")): rec})

    raw_rows = []
    with RAW_CSV.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            raw_rows.append(dict(row))

    # Pass 1: Fix #873, backfill legacy grades, compute fingerprints
    enriched = []
    graded_fingerprints = {}

    for row in raw_rows:
        cid_str = str(row.get("cluster_id", "")).strip()
        if not cid_str.isdigit():
            continue
        cid = int(cid_str)
        r_meta = ranked_map.get(cid, {})
        win_lines = r_meta.get("window_lines", ())

        meter = str(row.get("meter_label", "")).strip()
        grade = str(row.get("fujita_grade", "")).strip()
        g1 = str(row.get("gate1_pct", "")).strip()
        fin = str(row.get("final_pct", "")).strip()

        # Manual correction: Cluster #873 -> Dactylic (M3)
        if cid == 873:
            meter = "Dactylic"
            grade = "M3"

        # Backfill missing grades/scores from spectrometer for legacy rows
        if not g1 and r_meta:
            g1 = str(r_meta.get("gate1_pct", ""))
        if not fin and r_meta:
            fin = str(r_meta.get("final_pct", ""))
        if not grade:
            if meter in ("Duple", "Noise_Prose", "Skipped"):
                grade = "M0"
            elif r_meta:
                grade = str(r_meta.get("fujita_grade", "M2"))
            else:
                grade = "M2"

        fp = poem_fingerprint(win_lines, row.get("first_line", ""))
        flier = detect_onset_flier(win_lines)

        item = {
            "cluster_id": cid,
            "meter_label": meter,
            "fujita_grade": grade,
            "gate1_pct": g1,
            "final_pct": fin,
            "has_onset_flier": "Yes" if flier else "No",
            "reprint_count": 1,
            "gid": row.get("gid", ""),
            "poem_header": row.get("poem_header", ""),
            "book_info": row.get("book_info", ""),
            "start_line": row.get("start_line", ""),
            "end_line": row.get("end_line", ""),
            "block_count": row.get("block_count", ""),
            "avg_syllables": row.get("avg_syllables", ""),
            "first_line": next(iter(win_lines), row.get("first_line", "")),
            "_fp": fp,
        }
        enriched.append(item)

        if meter not in ("Skipped", "Noise_Prose") and fp:
            if fp not in graded_fingerprints:
                graded_fingerprints.update({fp: (meter, grade)})

    # Pass 2: Separate Skipped into Duplicate_Reprint vs undecided Skipped, count reprints
    fp_totals = Counter(it.get("_fp") for it in enriched if it.get("_fp"))
    seen_unique_fps = set()
    final_rows = []

    for it in enriched:
        fp = it.get("_fp", "")
        meter = it.get("meter_label")
        if meter == "Skipped" and fp in graded_fingerprints:
            orig_m, orig_g = graded_fingerprints.get(fp)
            it.update({
                "meter_label": "Duplicate_Reprint",
                "fujita_grade": orig_g,
            })
        elif meter not in ("Skipped", "Noise_Prose", "Duplicate_Reprint") and fp:
            if fp in seen_unique_fps:
                it.update({"meter_label": "Duplicate_Reprint"})
            else:
                seen_unique_fps.add(fp)

        it.update({"reprint_count": fp_totals.get(fp, 1) if fp else 1})
        final_rows.append(it)

    with CLEAN_CSV.open("w", encoding="utf-8", newline="") as wf:
        writer = csv.DictWriter(wf, fieldnames=OUT_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for r in final_rows:
            writer.writerow(r)

    # Build Book 1 Summary Tables
    grades_order = ("M5", "M4", "M3", "M2", "M1", "M0", "MH")
    matrix = defaultdict(Counter)
    total_by_meter = Counter()
    total_by_grade = Counter()

    for r in final_rows:
        m = r.get("meter_label")
        g = r.get("fujita_grade")
        matrix[m][g] += 1
        total_by_meter[m] += 1
        total_by_grade[g] += 1

    md_lines = [
        "# Book 1 Empirical Prosody Triage Summary",
        "",
        f"**Total Reviewed Clusters:** {len(final_rows)}",
        "",
        "## Meter × Meter Fujita Scale Breakdown",
        "",
        "| Meter Category | M5 | M4 | M3 | M2 | M1 | M0 | MH | Total |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for m_name in sorted(total_by_meter.keys()):
        counts_str = " | ".join(str(matrix[m_name][g]) for g in grades_order)
        md_lines.append(f"| **{m_name}** | {counts_str} | **{total_by_meter[m_name]}** |")

    tot_str = " | ".join(f"**{total_by_grade[g]}**" for g in grades_order)
    md_lines.append(f"| **Total** | {tot_str} | **{len(final_rows)}** |")

    SUMMARY_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print("\n".join(md_lines))
    print(f"\nSaved cleaned CSV -> {CLEAN_CSV}")
    print(f"Saved Markdown summary -> {SUMMARY_MD}")


if __name__ == "__main__":
    main()
