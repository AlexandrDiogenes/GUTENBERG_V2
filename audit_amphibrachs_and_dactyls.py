import json
import re
from itertools import islice
from pathlib import Path

try:
    import pronouncing
    def word_stresses(word: str):
        phones = pronouncing.phones_for_word(word)
        if not phones:
            return None
        digits = tuple(int(ch) for ch in phones.pop(0) if ch.isdigit())
        return digits if digits else None
except ImportError:
    from nltk.corpus import cmudict
    _CMU = cmudict.dict()
    def word_stresses(word: str):
        entries = _CMU.get(word)
        if not entries:
            return None
        digits = tuple(int(ch) for ph in entries.copy().pop(0) if ch.endswith(("0", "1", "2")))
        return digits if digits else None

BASE_DIR = Path(__file__).resolve().parent / "output"
TRIAGE_IN = BASE_DIR / "NonDuple_Remaining_For_Triage.jsonl"
DACTYL_IN = BASE_DIR / "spectrometer_peels" / "3_Dactylic_Candidates.jsonl"

ALL_BUCKETS = (
    "NonDuple_Remaining_For_Triage.jsonl",
    "Duple_Monosyllable_Review.jsonl",
    "Duple_Mixed_Parity_Review.jsonl",
    "Prose_And_Editorial_Noise.jsonl",
    "Iambic_Clean.jsonl",
    "Trochaic_Clean.jsonl",
    "Duple_Substituted.jsonl",
)

AMPHI_BENCHMARKS = (
    ("The Old Oaken Bucket", "Samuel Woodworth", "old oaken bucket", "dear to this heart"),
    ("Coronach", "Walter Scott", "coronach", "gone on the mountain"),
)

def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()

def line_to_tokens(line: str):
    words = re.findall(r"[a-zA-Z]+(?:'[a-zA-Z]+)*", line.lower())
    if not words:
        return None
    syms = []
    for w in words:
        st = word_stresses(w)
        if st is None:
            return None
        if len(st) == 1:
            syms.append("?")
        else:
            syms.extend(str(d) for d in st)
    return tuple(syms)

def score_amphibrach_line(syms: tuple) -> tuple:
    n = len(syms)
    if n < 6 or n % 3 != 0:
        return (0, max(1, n // 3))
    first_sym = next(islice(syms, 0, 1))
    last_sym = next(islice(syms, n - 1, n))
    if first_sym == "1" or last_sym != "0":
        return (0, n // 3)
    nf = n // 3
    mf = sum(
        1 for i in range(nf)
        if all(not ((s == "1" and t != 1) or (s == "0" and t != 0))
               for s, t in zip(islice(syms, i * 3, (i + 1) * 3), (0, 1, 0)))
    )
    return (mf, nf)

def main():
    print("=== 1. YOUR 9 NEW DACTYLIC M3+ CANDIDATES ===")
    if DACTYL_IN.exists():
        for idx, line in enumerate(DACTYL_IN.open("r", encoding="utf-8"), 1):
            if not line.strip():
                continue
            r = json.loads(line)
            print(f"\n  [{idx}] gid:{r.get('gid')} | blocks:{r.get('block_count')} | {r.get('nearest_poem_header')} -> {r.get('gate1_ratio')*100:.1f}% ({r.get('gate1_fujita')})")
            for sl in r.get("sample_lines", ()):
                print(f"      {sl}")

    print("\n=== 2. AMPHIBRACH BENCHMARK LOCATOR ('OLD OAKEN BUCKET' & 'CORONACH') ===")
    for fname in ALL_BUCKETS:
        fpath = BASE_DIR / fname
        if not fpath.exists():
            continue
        for line in fpath.open("r", encoding="utf-8"):
            if not line.strip():
                continue
            blob = normalize(line)
            for title, author, kw1, kw2 in AMPHI_BENCHMARKS:
                if kw1 in blob or kw2 in blob:
                    rec = json.loads(line)
                    print(f"  [FOUND in {fname}] gid:{rec.get('gid')} | blocks:{rec.get('block_count', '?')} | header:{rec.get('nearest_poem_header', '?')} -> {title} ({author})")
                    for sl in rec.get("sample_lines", rec.get("lines", ())):
                        print(f"      {sl}")

    print("\n=== 3. FULL-CORPUS AMPHIBRACH CHECK (ALL 9,392 CLUSTERS, block_count >= 1) ===")
    hits = []
    for line in TRIAGE_IN.open("r", encoding="utf-8"):
        if not line.strip():
            continue
        rec = json.loads(line)
        valid = tuple(p for p in (line_to_tokens(ln) for ln in rec.get("sample_lines", ())) if p)
        if not valid:
            continue
        low_edges = sum(
            1 for p in valid
            if next(islice(p, 0, 1)) != "1" and next(islice(p, len(p) - 1, len(p))) == "0"
        )
        edge_rate = round(low_edges / len(valid), 3)
        res = tuple(score_amphibrach_line(p) for p in valid)
        amp_ratio = round(sum(mf for mf, tf in res) / max(1, sum(tf for mf, tf in res)), 4)
        if amp_ratio >= 0.60 and edge_rate >= 0.50:
            rec["amphibrach_ratio"] = amp_ratio
            rec["low_start_end_rate"] = edge_rate
            hits.append(rec)

    hits.sort(key=lambda x: (x.get("amphibrach_ratio", 0.0), x.get("block_count", 1)), reverse=True)
    print(f"Total clusters >= 60% Amphibrachic (all block counts): {len(hits)}")
    for idx, h in enumerate(islice(hits, 15), 1):
        print(f"\n  [{idx}] gid:{h.get('gid')} | blocks:{h.get('block_count')} | {h.get('nearest_poem_header')} -> {h.get('amphibrach_ratio')*100:.1f}% (edge_rate={h.get('low_start_end_rate')})")
        for sl in h.get("sample_lines", ()):
            print(f"      {sl}")

if __name__ == "__main__":
    main()
