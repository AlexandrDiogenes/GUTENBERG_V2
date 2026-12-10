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
BENCHMARK_IN = BASE_DIR / "Known_Benchmark_Hits.jsonl"
SPEC_DIR = BASE_DIR / "spectrometer_peels"

TEMPLATES = {
    "Dactylic":       ((1, 0, 0),    "3_Dactylic_Candidates.jsonl", False, True),
    "Anapestic":      ((0, 0, 1),    "4_Residual_Anapestic_Pool.jsonl", True, False),
    "Amphimacer":     ((1, 0, 1),    "1_DoubleStress_Triple_Candidates.jsonl", False, True),
    "Bacchius":       ((0, 1, 1),    "1_DoubleStress_Triple_Candidates.jsonl", True, False),
    "Antibacchius":   ((1, 1, 0),    "1_DoubleStress_Triple_Candidates.jsonl", False, True),
    "Choriambic":     ((1, 0, 0, 1), "2_Quadruple_Meter_Candidates.jsonl", True, True),
    "Ionic_Minore":   ((0, 0, 1, 1), "2_Quadruple_Meter_Candidates.jsonl", True, False),
    "Ionic_Maiore":   ((1, 1, 0, 0), "2_Quadruple_Meter_Candidates.jsonl", False, True),
    "Antispastic":    ((0, 1, 1, 0), "2_Quadruple_Meter_Candidates.jsonl", True, True),
    "Paeon_Primus":   ((1, 0, 0, 0), "2_Quadruple_Meter_Candidates.jsonl", False, True),
    "Paeon_Secundus": ((0, 1, 0, 0), "2_Quadruple_Meter_Candidates.jsonl", True, True),
    "Paeon_Tertius":  ((0, 0, 1, 0), "2_Quadruple_Meter_Candidates.jsonl", True, True),
    "Paeon_Quartus":  ((0, 0, 0, 1), "2_Quadruple_Meter_Candidates.jsonl", True, False),
}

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

def score_line(syms: tuple, foot: tuple, allow_ana: bool, allow_cat: bool):
    flen = len(foot)
    n_syl = len(syms)
    cands = [(syms, 0)]
    if n_syl > flen:
        if allow_ana:
            cands.append((tuple(islice(syms, 1, None)), 1))
        if allow_cat:
            cands.append((tuple(islice(syms, 0, n_syl - 1)), 1))
            if flen == 3 and n_syl > flen + 1:
                cands.append((tuple(islice(syms, 0, n_syl - 2)), 1))

    best_mf, best_tf, best_pen = 0, max(1, n_syl // flen), 99
    for sub, pen in cands:
        nf = len(sub) // flen
        if nf == 0 or len(sub) % flen != 0:
            continue
        mf = 0
        for i in range(nf):
            chunk = tuple(islice(sub, i * flen, (i + 1) * flen))
            if all(not ((s == "1" and t != 1) or (s == "0" and t != 0)) for s, t in zip(chunk, foot)):
                mf += 1
        if mf * best_tf > best_mf * nf or (mf * best_tf == best_mf * nf and pen < best_pen):
            best_mf, best_tf, best_pen = mf, nf, pen
    return (best_mf, best_tf)

def fujita_tier(r: float) -> str:
    return "M4" if r >= 0.90 else "M3" if r >= 0.75 else "M2" if r >= 0.51 else "M1" if r >= 0.35 else "M0"

def analyze(rec: dict) -> dict:
    valid = tuple(p for p in (line_to_tokens(ln) for ln in rec.get("sample_lines", ())) if p)
    if not valid:
        rec.update(gate1_best_meter="OOV", gate1_ratio=0.0, gate1_fujita="M0", anchor_density=0.0, clashes_per_line=0.0, all_gate1_scores={})
        return rec
    tot_syl = sum(len(p) for p in valid)
    dens = (sum(p.count("1") for p in valid) + 0.45 * sum(p.count("?") for p in valid)) / max(1, tot_syl)
    clashes = sum(1 for p in valid for a, b in zip(p, islice(p, 1, None)) if a == "1" and b == "1") / len(valid)
    scores = {}
    for name, (foot, _, ana, cat) in TEMPLATES.items():
        res = tuple(score_line(p, foot, ana, cat) for p in valid)
        scores[name] = round(sum(mf for mf, tf in res) / max(1, sum(tf for mf, tf in res)), 4)
    bm = max(scores, key=scores.get)
    br = scores.get(bm, 0.0)
    rec.update(gate1_best_meter=bm, gate1_ratio=br, gate1_fujita=fujita_tier(br), anchor_density=round(dens, 3), clashes_per_line=round(clashes, 3), all_gate1_scores=scores)
    return rec

def main():
    SPEC_DIR.mkdir(parents=True, exist_ok=True)
    if BENCHMARK_IN.exists():
        print("=== BENCHMARK CHECK ===")
        for line in BENCHMARK_IN.open("r", encoding="utf-8"):
            if line.strip():
                r = analyze(json.loads(line))
                sc = r.get("all_gate1_scores", {})
                print(f"  {r.get('benchmark_title')} (Human:{r.get('upgraded_fujita')}) -> {r.get('gate1_best_meter')} {r.get('gate1_ratio')*100:.1f}% ({r.get('gate1_fujita')}) | Dactyl={sc.get('Dactylic',0)*100:.1f}% Anapest={sc.get('Anapestic',0)*100:.1f}%")

    buckets = {b: [] for _, b, _, _ in TEMPLATES.values()}
    total = 0
    for line in TRIAGE_IN.open("r", encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("block_count", 1) < 2:
            continue
        total += 1
        r = analyze(r)
        m, ratio, dens, cl, sc = r.get("gate1_best_meter"), r.get("gate1_ratio"), r.get("anchor_density"), r.get("clashes_per_line"), r.get("all_gate1_scores")
        if m in {"Amphimacer", "Bacchius", "Antibacchius"} and ratio >= 0.51 and dens >= 0.52 and cl >= 0.5:
            buckets.get("1_DoubleStress_Triple_Candidates.jsonl").append(r)
        elif (m in {"Choriambic", "Ionic_Minore", "Ionic_Maiore", "Antispastic"} and ratio >= 0.51 and cl >= 0.5) or (m.startswith("Paeon_") and ratio >= 0.51 and dens <= 0.30):
            buckets.get("2_Quadruple_Meter_Candidates.jsonl").append(r)
        elif sc.get("Dactylic", 0) >= 0.51 and sc.get("Dactylic", 0) > sc.get("Anapestic", 0):
            r.update(gate1_best_meter="Dactylic", gate1_ratio=sc.get("Dactylic"), gate1_fujita=fujita_tier(sc.get("Dactylic")))
            buckets.get("3_Dactylic_Candidates.jsonl").append(r)
        else:
            buckets.get("4_Residual_Anapestic_Pool.jsonl").append(r)

    print(f"\n=== SPECTROMETER PEEL ({total:,} MULTI-STANZA CLUSTERS) ===")
    for fname in sorted(buckets):
        items = sorted(buckets.get(fname), key=lambda x: x.get("gate1_ratio", 0.0), reverse=True)
        (SPEC_DIR / fname).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items) + ("\n" if items else ""), encoding="utf-8")
        m3 = sum(1 for x in items if x.get("gate1_ratio", 0.0) >= 0.75)
        m2 = sum(1 for x in items if x.get("gate1_ratio", 0.0) >= 0.51)
        print(f"  {fname:<42} Total: {len(items):>4} | M3+: {m3:>3} | M2+: {m2:>4}")

if __name__ == "__main__":
    main()
