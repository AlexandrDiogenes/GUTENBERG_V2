import gzip
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pronouncing  # Install via: pip install pronouncing

BASE_DIR = Path(__file__).resolve().parent
CORPUS_PATH = BASE_DIR / "corpus" / "gutenberg-poetry-v001.ndjson.gz"
OUTPUT_DIR = BASE_DIR / "output"

# Set to 10 for a fast smoke test; set to None to run all 1,191 books
MAX_BOOKS: Optional[int] = None

MIN_SYLLABLES = 4
MAX_SYLLABLES = 24
DUPLE_PARITY_THRESHOLD = 0.85
START_MARGIN = 2
END_MARGIN = 2
SPINE_BLOCK_THRESHOLD = 0.50

WORD_RE = re.compile(r"[a-zA-Z']+")
STRESS_RE = re.compile(r"\d")
ROMAN_NUMERAL_RE = re.compile(r"^[IVXLCDM]+\.?$")
STAGE_DIR_RE = re.compile(r"^\[.*\]$|^\(.*\)$")

# Historical poetic contractions missing from CMUdict
POETIC_OVERRIDES: Dict[str, List[Optional[int]]] = {
    "o'er": [None],
    "e'er": [None],
    "ne'er": [None],
    "whene'er": list((0, 1)),
    "whate'er": list((0, 1)),
    "where'er": list((0, 1)),
    "howe'er": list((0, 1)),
    "'tis": [None],
    "'twas": [None],
    "'twere": [None],
    "'twill": [None],
    "'twould": [None],
    "'gainst": [None],
    "'mid": [None],
    "'midst": [None],
    "'mong": [None],
    "'mongst": [None],
    "'neath": [None],
    "'round": [None],
    "'tween": [None],
    "th'": list((0,)),
    "t'": list((0,)),
    "heav'n": [None],
    "ev'n": [None],
    "giv'n": [None],
    "sev'n": [None],
    "fall'n": [None],
    "stol'n": [None],
    "ta'en": [None],
    "e'en": [None],
    "pow'r": [None],
    "flow'r": [None],
    "show'r": [None],
    "tow'r": [None],
    "spir't": [None],
    "wand'ring": list((1, 0)),
    "diff'rent": list((1, 0)),
    "ev'ry": list((1, 0)),
    "mem'ry": list((1, 0)),
}

_WORD_CACHE: Dict[str, Optional[List[Optional[int]]]] = {}


@dataclass
class LineScan:
    gid: str
    line_num: int
    text: str
    lexical_stresses: List[Optional[int]]


def is_noise_line(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if STAGE_DIR_RE.match(stripped):
        return True
    if ROMAN_NUMERAL_RE.match(stripped):
        return True
    alpha_chars = [c for c in stripped if c.isalpha()]
    if len(alpha_chars) >= 3 and stripped.isupper():
        return True
    return False


def _phones_to_stress_list(phones: str) -> List[Optional[int]]:
    stresses_raw = [int(s) for s in STRESS_RE.findall(phones)]
    if len(stresses_raw) <= 1:
        return [None] * len(stresses_raw)
    return [1 if s == 1 else 0 for s in stresses_raw]


def scan_word(word: str) -> Optional[List[Optional[int]]]:
    w_raw = word.lower()
    if w_raw in POETIC_OVERRIDES:
        return POETIC_OVERRIDES[w_raw]

    w = w_raw.strip("'")
    if not w:
        return []
    if w in POETIC_OVERRIDES:
        return POETIC_OVERRIDES[w]
    if w in _WORD_CACHE:
        return _WORD_CACHE[w]
    if "-" in w:
        parts = [p for p in w.split("-") if p]
        combined: List[Optional[int]] = []
        for p in parts:
            p_scan = scan_word(p)
            if p_scan is None:
                _WORD_CACHE[w] = None
                return None
            combined.extend(p_scan)
        _WORD_CACHE[w] = combined
        return combined


    if w.endswith("'d") and len(w) > 3:
        stem_phones = pronouncing.phones_for_word(w[:-2] + "e") or pronouncing.phones_for_word(w[:-2])
        if stem_phones:
            res = _phones_to_stress_list(stem_phones.pop(0))
            _WORD_CACHE[w] = res
            return res

    phones_list = pronouncing.phones_for_word(w)
    if not phones_list:
        _WORD_CACHE[w] = None
        return None

    res = _phones_to_stress_list(phones_list.pop(0))
    _WORD_CACHE[w] = res
    return res


def scan_line(gid: str, line_num: int, text: str) -> Optional[LineScan]:
    if is_noise_line(text):
        return None
    words = WORD_RE.findall(text)
    if not words:
        return None

    flat_stresses: List[Optional[int]] = []
    for w in words:
        w_scan = scan_word(w)
        if w_scan is None:
            return None
        flat_stresses.extend(w_scan)

    return LineScan(gid=gid, line_num=line_num, text=text, lexical_stresses=flat_stresses)
def pass1_regularity_filter(block: List[LineScan]) -> Optional[str]:
    lengths = [len(line.lexical_stresses) for line in block]
    if any(n < MIN_SYLLABLES or n > MAX_SYLLABLES for n in lengths):
        return None

    l1, l2, l3, l4 = lengths
    if (max(lengths) - min(lengths)) <= 1:
        return "Uniform"
    if abs(l1 - l3) <= 1 and abs(l2 - l4) <= 1:
        return "Alternating"
    return None


def pass2_parity_sieve(block: List[LineScan]) -> Tuple[str, float]:
    even_1s = 0
    odd_1s = 0
    for line in block:
        for idx_0, st in enumerate(line.lexical_stresses):
            if st == 1:
                if (idx_0 + 1) % 2 == 0:
                    even_1s += 1
                else:
                    odd_1s += 1

    total_1s = even_1s + odd_1s
    if total_1s == 0:
        return "Clean_Duple_Pile", 1.0

    dominant_ratio = max(even_1s, odd_1s) / total_1s
    pile = "Clean_Duple_Pile" if dominant_ratio >= DUPLE_PARITY_THRESHOLD else "Messy_NonDuple_Pile"
    return pile, round(dominant_ratio, 3)


def pass3_interior_spine_split(block: List[LineScan]) -> Tuple[str, float, List[int]]:
    line_scores: List[float] = []
    for line in block:
        n = len(line.lexical_stresses)
        s_m = min(START_MARGIN, max(0, (n - 2) // 2))
        e_m = min(END_MARGIN, max(0, (n - 2) // 2))
        even_h, odd_h = 0, 0
        for idx_0 in range(s_m, n - e_m):
            if line.lexical_stresses[idx_0] == 1:
                if (idx_0 + 1) % 2 == 0:
                    even_h += 1
                else:
                    odd_h += 1
        tot = even_h + odd_h
        line_scores.append((even_h - odd_h) / tot if tot > 0 else 0.0)

    active = [s for s in line_scores if s != 0.0]
    if not active:
        return "Duple_Monosyllable_Review", 0.0, []

    block_score = round(sum(active) / len(active), 3)
    if block_score >= SPINE_BLOCK_THRESHOLD:
        shifted = [i for i, s in enumerate(line_scores) if s <= -0.5]
        return "Iambic_Clean", block_score, shifted
    elif block_score <= -SPINE_BLOCK_THRESHOLD:
        shifted = [i for i, s in enumerate(line_scores) if s >= 0.5]
        return "Trochaic_Clean", block_score, shifted

    return "Duple_Mixed_Parity_Review", block_score, []


def run_sieve() -> None:
    if not CORPUS_PATH.exists():
        raise FileNotFoundError(f"Corpus not found at: {CORPUS_PATH}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_names = [
        "Iambic_Clean",
        "Trochaic_Clean",
        "Messy_NonDuple_Pile",
        "Duple_Monosyllable_Review",
        "Duple_Mixed_Parity_Review",
    ]
    writers = {
        name: open(OUTPUT_DIR / f"{name}.jsonl", "w", encoding="utf-8")
        for name in output_names
    }

    counts = Counter()
    current_gid: Optional[str] = None
    buffer: List[LineScan] = []

    try:
        with gzip.open(CORPUS_PATH, "rt", encoding="utf-8") as f:
            for line_idx, raw in enumerate(f):
                rec = json.loads(raw)
                gid = str(rec["gid"])

                if gid != current_gid:
                    current_gid = gid
                    buffer.clear()
                    counts["books_processed"] += 1
                    if MAX_BOOKS is not None and counts["books_processed"] > MAX_BOOKS:
                        counts["books_processed"] -= 1
                        break

                counts["lines_read"] += 1
                scanned = scan_line(gid, line_idx, rec["s"])
                if scanned is None:
                    buffer.clear()
                    counts["lines_skipped_noise_or_oov"] += 1
                    continue

                buffer.append(scanned)
                if len(buffer) == 4:
                    stanza_shape = pass1_regularity_filter(buffer)
                    if stanza_shape is None:
                        counts["Pass1_Window_Slides"] += 1
                        buffer.pop(0)
                        continue

                    counts[f"Pass1_{stanza_shape}"] += 1
                    pile, parity_ratio = pass2_parity_sieve(buffer)

                    first_line = next(iter(buffer))
                    record_out = {
                        "gid": gid,
                        "start_line": first_line.line_num,
                        "stanza_shape": stanza_shape,
                        "syllable_lengths": [len(x.lexical_stresses) for x in buffer],
                        "parity_ratio": parity_ratio,
                        "lines": [x.text for x in buffer],
                    }

                    if pile == "Messy_NonDuple_Pile":
                        counts["Messy_NonDuple_Pile"] += 1
                        writers["Messy_NonDuple_Pile"].write(json.dumps(record_out) + "\n")
                    else:
                        sub_label, spine_score, shifted = pass3_interior_spine_split(buffer)
                        counts[sub_label] += 1
                        if shifted:
                            counts["Anacrusis_Shifted_Blocks"] += 1
                        record_out["spine_score"] = spine_score
                        record_out["anacrusis_shifted_lines"] = shifted
                        writers[sub_label].write(json.dumps(record_out) + "\n")

                    buffer.clear()
    finally:
        for w in writers.values():
            w.close()

    print("\n=== GUTENBERG PROSODY SIEVE SUMMARY ===")
    for k, v in counts.items():
        print(f"  {k}: {v:,}")
    print(f"\nOutput written to: {OUTPUT_DIR}")


if __name__ == "__main__":
    run_sieve()
