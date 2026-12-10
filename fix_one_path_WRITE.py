# fix_one_path_WRITE.py — WRITES, one file only: upgrade_all_v4.py
# usage: python fix_one_path_WRITE.py upgrade_all_v4.py
import sys
from pathlib import Path

target = Path(sys.argv[1])
text = target.read_text(encoding="utf-8")

backup = target.with_suffix(target.suffix + ".old")
if not backup.exists():
    backup.write_text(text, encoding="utf-8")
    print(f"Backup created: {backup.name}")
else:
    print(f"Backup already exists: {backup.name}, not overwriting")

replacements = [
    (
        'BASE = Path(r"C:\\INSTALLS\\GUTENBERG")',
        'BASE = Path(__file__).resolve().parent'
    ),
]

for old, new in replacements:
    if old in text:
        text = text.replace(old, new)
        print(f"  - {old}")
        print(f"  + {new}")
    else:
        print(f"  NOT FOUND (skipped): {old}")

target.write_text(text, encoding="utf-8")
print(f"Wrote: {target.name}")