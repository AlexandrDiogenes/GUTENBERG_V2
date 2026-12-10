# build_03_final.py — BOM-safe version
import csv
from pathlib import Path

SRC1 = Path("output/01_NonDuple_All.csv")
SRC2 = Path("output/02B_Trochaic_Fixed.csv")
OUT = Path("output/03_AllButIambic.csv")

COLS = ["gid","meter_confirmed","source_pile","gate1_best_meter","title","first_line","start_line","end_line","fujita","gate1_ratio","amphibrach_ratio","low_start_end_rate","anchor_density","clashes_per_line","block_count","avg_syllables"]

def read_01():
    with SRC1.open(encoding="utf-8-sig", newline="") as f:
        filtered = (ln for ln in f if not ln.lstrip("\ufeff").startswith("#"))
        return list(csv.DictReader(filtered))

rows1 = read_01()
print(f"NonDuple read: {len(rows1):,} | first gid: {rows1[0].get('gid')} | meter: {rows1[0].get('meter_confirmed')} | title: {rows1[0].get('title')}")

with SRC2.open(encoding="utf-8-sig", newline="") as f:
    rows2 = list(csv.DictReader(f))
print(f"Trochaic read: {len(rows2):,} | first gid: {rows2[0].get('gid')}")

with OUT.open("w", encoding="utf-8", newline="") as f:
    f.write(f"# METERS=Dactylic,Anapestic,Anapestic_Pool,Trochaic | SOURCES=3_Dactylic_Candidates.jsonl,4_Residual_Anapestic_Pool.jsonl,4B_Anapestic_Residual.jsonl,Trochaic_Clean.jsonl | ROWS_NonDuple={len(rows1)} | ROWS_Trochaic={len(rows2)} | TOTAL={len(rows1)+len(rows2)} | DATE=2026-12-09 | TITLE=nearest_poem_header | FUJITA=gate1_fujita | NOTE=Iambic excluded, in 02A_Iambic_Fixed.csv\n")
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    for r in rows1:
        w.writerow({c: r.get(c, "") for c in COLS})
    for r in rows2:
        w.writerow({
            "gid": r.get("gid",""), "meter_confirmed": "Trochaic", "source_pile": "Trochaic_Clean.jsonl",
            "gate1_best_meter": "Trochaic", "title": r.get("title",""), "first_line": r.get("first_line",""),
            "start_line": r.get("start_line",""), "end_line": r.get("end_line",""),
            "fujita": r.get("gate1_fujita",""), "gate1_ratio": r.get("gate1_ratio",""),
            "amphibrach_ratio": "", "low_start_end_rate": "", "anchor_density": "", "clashes_per_line": "",
            "block_count": r.get("block_count",""), "avg_syllables": r.get("avg_syllables",""),
        })
print(f"Wrote {OUT} — TOTAL {len(rows1)+len(rows2):,}")