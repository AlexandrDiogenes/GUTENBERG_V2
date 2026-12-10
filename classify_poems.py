import csv
import gzip
import json
import msvcrt
import os
from itertools import islice
from pathlib import Path

RANKED_FILE = Path(__file__).resolve().parent / "output" / "spectrometer_12line" / "Ranked_12Line_Candidates.jsonl"
CORPUS_FILE = Path(__file__).resolve().parent / "corpus" / "gutenberg-poetry-v001.ndjson.gz"
CSV_OUT = Path(__file__).resolve().parent / "output" / "Classified_Poems.csv"

METER_KEYS = {
    "a": "Anapestic",
    "d": "Dactylic",
    "m": "Amphibrachic",
    "c": "Choriambic",
    "r": "Rare_DoubleTriple_Ionic",
    "u": "Duple",
    "n": "Noise_Prose",
    "s": "Skipped",
}

GRADE_KEYS = {
    "5": "M5",
    "4": "M4",
    "3": "M3",
    "2": "M2",
    "1": "M1",
    "0": "M0",
    "h": "MH",
}

CSV_HEADERS = (
    "cluster_id", "meter_label", "fujita_grade", "gate1_pct", "final_pct",
    "gid", "poem_header", "book_info", "start_line", "end_line",
    "block_count", "avg_syllables", "first_line"
)


def load_done_ids():
    done = {}
    if not CSV_OUT.exists():
        return done
    with CSV_OUT.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cid_raw = row.get("cluster_id", "").strip()
            if cid_raw.isdigit():
                lbl = row.get("meter_label", "")
                grd = row.get("fujita_grade", "")
                tag = f"{lbl}({grd})" if grd else lbl
                done.update({int(cid_raw): tag})
    return done


def fetch_extra_lines(target_gid, start_line, count=24):
    if not CORPUS_FILE.exists():
        return ("(Corpus file not found)",)
    out = []
    with gzip.open(CORPUS_FILE, "rt", encoding="utf-8", errors="replace") as f:
        for idx, raw in enumerate(f, 1):
            if idx < start_line:
                continue
            if idx >= start_line + count:
                break
            rec = json.loads(raw)
            if str(rec.get("gid", "")) != str(target_gid):
                break
            out.append(rec.get("s", "").strip())
    return tuple(out)


def prompt_fujita_grade(auto_grade):
    print("\nScale: M5 (96-100% Acat) | M4 (90-95%) | M3 (75-89%) | M2 (51-74%) | M1 (35-50%) | M0 (<35%) | [H] MH")
    print(f"Press 5, 4, 3, 2, 1, 0, H  -- or [Enter] to accept Auto ({auto_grade})")
    while True:
        g_key = msvcrt.getch().decode("utf-8", errors="ignore").lower()
        if g_key in ("\r", "\n"):
            return auto_grade
        if g_key in GRADE_KEYS:
            return GRADE_KEYS.get(g_key)


def main():
    if not RANKED_FILE.exists():
        print("Missing Ranked_12Line_Candidates.jsonl. Run spectrometer_12line.py first.")
        return

    candidates = []
    with RANKED_FILE.open("r", encoding="utf-8") as rf:
        for line in rf:
            if line.strip():
                candidates.append(json.loads(line))

    done = load_done_ids()

    file_exists = CSV_OUT.exists()
    csv_file = CSV_OUT.open("a", encoding="utf-8", newline="")
    writer = csv.DictWriter(csv_file, fieldnames=CSV_HEADERS, extrasaction="ignore")
    if not file_exists:
        writer.writeheader()

    try:
        for item in candidates:
            cid = item.get("cluster_id")
            if cid in done:
                continue

            extra_shown = False
            show_codes = False
            auto_meter = item.get("detected_meter", "Unclassified")
            auto_grade = item.get("fujita_grade", "M0")
            g1_pct = item.get("gate1_pct", 0.0)
            fin_pct = item.get("final_pct", 0.0)

            while True:
                os.system("cls")
                counts = {}
                for lbl in done.values():
                    counts.update({lbl: counts.get(lbl, 0) + 1})
                tally = " | ".join(f"{k}: {v}" for k, v in sorted(counts.items()))

                print(f"=== GUTENBERG 12-LINE METER TRIAGE ({len(done)} / {len(candidates)} ranked reviewed) ===")
                print("Scale: M5:96-100%(Acat) | M4:90-95% | M3:75-89% | M2:51-74% | M1:35-50% | M0:<35% | MH:>=80% Comp")
                if tally:
                    print(f"Tally -> {tally}")
                print("-" * 86)
                print(f"Cluster #{cid} | GID: {item.get('gid')} | Blocks: {item.get('block_count')} | Avg Syls: {item.get('avg_syllables')}")
                print(f"Auto-Sieve: {auto_meter} -> {auto_grade} (Gate1: {g1_pct}% | Final: {fin_pct}%)")
                book_short = "".join(islice(str(item.get("book_info", "")), 76))
                print(f"Book:   {book_short}")
                print(f"Header: {item.get('nearest_poem_header')}")
                print("-" * 86)

                if not extra_shown:
                    win_lines = item.get("window_lines", ())
                    enc_lines = item.get("encoded_lines", ())
                    for idx, ln in enumerate(win_lines):
                        if show_codes and idx < len(enc_lines):
                            code = next(islice(enc_lines, idx, idx + 1))
                            print(f"  {ln}   [{code}]")
                        else:
                            print(f"  {ln}")
                else:
                    for ln in fetch_extra_lines(item.get("gid"), item.get("start_line"), 24):
                        print(f"  {ln}")

                print("-" * 86)
                print("[Enter] Accept Auto  [A] Anapest  [D] Dactyl  [M] Amphibrach  [C] Choriamb  [R] Rare/Ionic")
                print("[U] Duple            [N] Noise    [E] Toggle 0/1/? Codes  [V] View 24 Lines  [S] Skip  [Q] Quit")

                key = msvcrt.getch().decode("utf-8", errors="ignore").lower()
                if key == "q":
                    print("\nSaved progress to output/Classified_Poems.csv. Goodbye!")
                    return
                if key == "v":
                    extra_shown = not extra_shown
                    continue
                if key == "e":
                    show_codes = not show_codes
                    continue

                if key in ("\r", "\n"):
                    label = auto_meter
                    grade = auto_grade
                elif key in METER_KEYS:
                    label = METER_KEYS.get(key)
                    if label in ("Duple", "Noise_Prose", "Skipped"):
                        grade = "M0"
                    else:
                        grade = prompt_fujita_grade(auto_grade)
                else:
                    continue

                win_lines = item.get("window_lines", ())
                first_ln = next(iter(win_lines), "")
                writer.writerow({
                    "cluster_id": cid,
                    "meter_label": label,
                    "fujita_grade": grade,
                    "gate1_pct": g1_pct,
                    "final_pct": fin_pct,
                    "gid": item.get("gid"),
                    "poem_header": item.get("nearest_poem_header"),
                    "book_info": item.get("book_info"),
                    "start_line": item.get("start_line"),
                    "end_line": item.get("end_line"),
                    "block_count": item.get("block_count"),
                    "avg_syllables": item.get("avg_syllables"),
                    "first_line": first_ln,
                })
                csv_file.flush()
                done.update({cid: f"{label}({grade})"})
                break
    finally:
        csv_file.close()


if __name__ == "__main__":
    main()
