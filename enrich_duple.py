# enrich_duple.py — add title + Fujita to Iambic_Clean / Trochaic_Clean
# Run from C:\INSTALLS\GUTENBERG
#   python enrich_duple.py --meter Trochaic --input output/Trochaic_Clean.jsonl --output output/02B_Trochaic_Fixed.csv
#   python enrich_duple.py --meter Iambic   --input output/Iambic_Clean.jsonl   --output output/02A_Iambic_Fixed.csv
import argparse, csv, gzip, json, re
from collections import defaultdict
from pathlib import Path

CORPUS = Path("corpus/gutenberg-poetry-v001.ndjson.gz")
CATALOG = Path("cache/pg_catalog.csv")
CATALOG_GZ = Path("cache/pg_catalog.csv.gz")

ROMAN_RE = re.compile(r"^[IVXLCDM]+\.?$")
SMALL_TITLE_WORDS = {"a","an","the","and","but","or","nor","for","yet","so","in","on","at","to","from","by","of","with","as","into"}
FUNC_WORDS = {"a","an","the","and","but","or","nor","for","yet","so","in","on","at","to","by","of","with","from","as","into","is","am","are","was","were","be","been","being","have","has","had","do","does","did","will","would","shall","should","can","could","may","might","must","that","which","who","whom","whose","it","its","he","him","his","she","her","hers","they","them","their","we","us","our","you","your","i","me","my","if","than","then"}
WORD_RE = re.compile(r"[a-zA-Z]+(?:'[a-zA-Z]+)*")

try:
    import pronouncing
    def word_stresses(w):
        p = pronouncing.phones_for_word(w)
        if not p: return None
        return tuple(int(c) for c in p[0] if c.isdigit())
except ImportError:
    from nltk.corpus import cmudict
    _CMU = cmudict.dict()
    def word_stresses(w):
        e = _CMU.get(w)
        if not e: return None
        return tuple(int(ch[-1]) for ph in e[0] if ch[-1].isdigit())

def clean_text(s):
    try: return s.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError): return s

def is_poem_heading(line):
    s = clean_text(line).strip().strip("_*\"'")
    if not s or len(s) > 70 or re.search(r"[,;:!?\-\u2014]$", s): return False
    words = s.split()
    if not (1 <= len(words) <= 8): return False
    if ROMAN_RE.match(s): return True
    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 4 and s.isupper(): return True
    if words[0][0].isupper():
        cw = [w.strip(".,'\"()[]") for w in words[1:]]
        cw = [w for w in cw if w and w.lower() not in SMALL_TITLE_WORDS]
        if cw and all(w[0].isupper() for w in cw): return True
    return False

def load_pg_catalog():
    catalog = {}
    target = CATALOG if CATALOG.exists() else (CATALOG_GZ if CATALOG_GZ.exists() else None)
    if not target: return catalog
    opener = (lambda p: p.open("r", encoding="utf-8", errors="replace")) if target == CATALOG else (lambda p: gzip.open(p, "rt", encoding="utf-8", errors="replace"))
    with opener(target) as f:
        for row in csv.DictReader(f):
            gid = (row.get("Text#") or "").strip()
            if gid:
                title = " ".join((row.get("Title") or "").split())
                author = " ".join((row.get("Authors") or "").split())
                catalog[gid] = f"{title} - {author}" if author else title
    return catalog

def build_local_title_index(needed_gids, target_lines_by_gid):
    book_banners = defaultdict(list); nearest = {}
    if not CORPUS.exists(): return book_banners, nearest
    sorted_targets = {g: sorted(v) for g, v in target_lines_by_gid.items()}
    idx_by_gid = defaultdict(int); last_header = {}; seen = defaultdict(int)
    with gzip.open(CORPUS, "rt", encoding="utf-8", errors="replace") as f:
        for global_ln, raw in enumerate(f, 1):
            rec = json.loads(raw); gid = str(rec.get("gid", ""))
            if gid not in needed_gids: continue
            text = clean_text(rec.get("s", "")).strip()
            seen[gid] += 1
            if seen[gid] <= 12 and text and len(book_banners[gid]) < 3: book_banners[gid].append(text)
            if is_poem_heading(text): last_header[gid] = text
            tl = sorted_targets.get(gid)
            if tl:
                i = idx_by_gid[gid]
                while i < len(tl) and tl[i] <= global_ln:
                    nearest[(gid, tl[i])] = last_header.get(gid, "(No header detected)"); i += 1
                idx_by_gid[gid] = i
    return book_banners, nearest

def encode_line(line):
    words = WORD_RE.findall(line.lower())
    if not words: return None
    syms = []
    for w in words:
        st = word_stresses(w)
        if not st: return None
        if len(st) == 1: syms.append("0" if w in FUNC_WORDS else "?")
        else:
            for d in st: syms.append("1" if d == 1 else "0")
    return tuple(syms)

def score_line(syms, meter):
    n = len(syms)
    if n < 4 or n % 2 != 0: return (0, max(1, n // 2), False)
    nf = n // 2; matched = 0; overruled = False
    for i in range(nf):
        a, b = syms[2*i], syms[2*i+1]
        if meter == "Iambic":
            if a == "1" or b == "0": overruled = True
            else: matched += 1
        else: # Trochaic: expect 10
            if a == "0" or b == "1": overruled = True
            else: matched += 1
    return (matched, nf, overruled)

def fujita_grade(pct, any_overruled):
    if pct >= 96.0 and not any_overruled: return "M5 (raw)"
    if pct >= 90.0 and not any_overruled: return "M4"
    if pct >= 75.0: return "M3"
    if pct >= 51.0: return "M2"
    if pct >= 35.0: return "M1"
    return "M0"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--meter", required=True, choices=["Iambic","Trochaic"]); ap.add_argument("--input", required=True); ap.add_argument("--output", required=True)
    a = ap.parse_args(); meter = a.meter
    # 1. Load blocks, group by gid -> poems (same gap rule as audit_iambic_fujita.py: gap <=3)
    by_gid = defaultdict(list)
    with open(a.input, encoding="utf8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line); by_gid[str(r.get("gid",""))].append(r)
    poems = []  # (gid, [blocks])
    for gid, blocks in by_gid.items():
        blocks.sort(key=lambda x: int(x.get("start_line",0)))
        cur = []; prev_end = -999
        for b in blocks:
            s = int(b.get("start_line",0)); end = s + len(b.get("lines",[]))
            if not cur or s <= prev_end + 3: cur.append(b); prev_end = end
            else:
                if sum(len(x.get("lines",[])) for x in cur) >= 8: poems.append((gid, cur))
                cur = [b]; prev_end = end
        if cur and sum(len(x.get("lines",[])) for x in cur) >= 8: poems.append((gid, cur))
    print(f"{meter}: {len(poems):,} poems (8+ lines) from {len(by_gid):,} gids")
    # 2. Titles — one corpus pass, same as triage_nonduple.py
    needed = {gid for gid, _ in poems}
    targets = defaultdict(set)
    for gid, blocks in poems: targets[gid].add(int(blocks[0].get("start_line",0)))
    print("Resolving book titles and nearest poem headers from local corpus...")
    catalog = load_pg_catalog(); banners, nearest = build_local_title_index(needed, targets)
    def book_label(gid):
        if gid in catalog: return catalog[gid]
        b = " / ".join(banners.get(gid, [])); return b if b else "(Book title not in opening lines)"
    # 3. Write CSV in same schema as 01_NonDuple_All.csv
    with open(a.output, "w", encoding="utf-8", newline="") as out:
        w = csv.writer(out)
        w.writerow(["meter","gid","book_info","title","start_line","end_line","block_count","avg_syllables","gate1_ratio","gate1_fujita","gate1_valid_lines","first_line"])
        for gid, blocks in poems:
            start = int(blocks[0].get("start_line",0)); end = int(blocks[-1].get("start_line",0)) + len(blocks[-1].get("lines",[]))
            all_lines = [clean_text(ln) for b in blocks for ln in b.get("lines",[])]
            syls = [s for b in blocks for s in b.get("syllable_lengths",[])]
            avg_syl = round(sum(syls)/len(syls),1) if syls else ""
            tot_m = tot_f = valid = 0; any_ov = False
            for ln in all_lines:
                syms = encode_line(ln)
                if syms:
                    m, nf, ov = score_line(syms, meter); tot_m += m; tot_f += nf; valid += 1
                    if ov: any_ov = True
            ratio = round((tot_m/tot_f)*100.0,1) if tot_f else 0.0
            w.writerow([meter, gid, book_label(gid), nearest.get((gid,start),"(No header detected)"), start, end, len(blocks), avg_syl, ratio, fujita_grade(ratio, any_ov), valid, all_lines[0] if all_lines else ""])
    print(f"Wrote {a.output}")
if __name__ == "__main__": main()