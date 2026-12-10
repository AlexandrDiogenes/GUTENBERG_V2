# fix_one_path.py — DRY RUN, one file at a time
# usage: python fix_one_path.py triage_nonduple.py
import sys
from pathlib import Path

target = Path(sys.argv[1])
text = target.read_text(encoding="utf-8")

print("=== FOUND ===")
for i, line in enumerate(text.splitlines(), 1):
    if "GUTENBERG" in line and ("BASE_DIR" in line or "Path(" in line or "C:" in line):
        print(f"{i}: {line.strip()}")

print("\nDry run only — nothing written yet.")