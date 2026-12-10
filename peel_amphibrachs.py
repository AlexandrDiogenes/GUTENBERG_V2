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

SPEC_DIR = Path(__file__).resolve().parent / "output" / "spectrometer_peels"
POOL_IN = SPEC_DIR / "4_Residual_Anapestic_Pool.jsonl"
AMPHI_OUT = SPEC_DIR / "4A_Amphibrachic_Confirmed.jsonl"
ANAPEST_OUT = SPEC_DIR / "4B_Anapestic_Residual.jsonl"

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
    amphi_hits, residual = [], []

    for line in POOL_IN.open("r", encoding="utf-8"):
        if not line.strip():
            continue
        rec = json.loads(line)
        valid = tuple(p for p in (line_to_tokens(ln) for ln in rec.get("sample_lines", ())) if p)

        if not valid:
            rec["amphibrach_ratio"] = 0.0
            rec["low_start_end_rate"] = 0.0
            residual.append(rec)
            continue

        low_edges = sum(
            1 for p in valid
            if next(islice(p, 0, 1)) != "1" and next(islice(p, len(p) - 1, len(p))) == "0"
        )
        edge_rate = round(low_edges / len(valid), 3)

        res = tuple(score_amphibrach_line(p) for p in valid)
        amp_ratio = round(sum(mf for mf, tf in res) / max(1, sum(tf for mf, tf in res)), 4)

        rec["amphibrach_ratio"] = amp_ratio
        rec["low_start_end_rate"] = edge_rate

        if amp_ratio >= 0.80 and edge_rate >= 0.75:
            rec["gate1_best_meter"] = "Amphibrachic"
            rec["gate1_ratio"] = amp_ratio
            rec["gate1_fujita"] = "M4" if amp_ratio >= 0.90 else "M3"
            amphi_hits.append(rec)
        else:
            rec["gate1_best_meter"] = "Anapestic_Pool"
            residual.append(rec)

    amphi_hits.sort(key=lambda x: x.get("amphibrach_ratio", 0.0), reverse=True)
    residual.sort(key=lambda x: x.get("amphibrach_ratio", 0.0), reverse=True)

    AMPHI_OUT.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in amphi_hits) + ("\n" if amphi_hits else ""), encoding="utf-8")
    ANAPEST_OUT.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in residual) + ("\n" if residual else ""), encoding="utf-8")

    print(f"Amphibrachic Confirmed (>=80%): {len(amphi_hits):>4} -> {AMPHI_OUT.name}")
    print(f"Anapestic Residual Pool:        {len(residual):>4} -> {ANAPEST_OUT.name}")
    for h in amphi_hits:
        print(f"  * gid:{h.get('gid')} | {h.get('nearest_poem_header')} | {h.get('amphibrach_ratio')*100:.1f}%")

if __name__ == "__main__":
    main()
