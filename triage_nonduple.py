import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

CORPUS_FILE = Path("corpus/gutenberg-poetry-v001.ndjson.gz")
INPUT_FILE = Path("output/Messy_NonDuple_Pile.jsonl")
CACHE_CATALOG_CSV = Path("cache/pg_catalog.csv")
CACHE_CATALOG_GZ = Path("cache/pg_catalog.csv.gz")

OUT_DUPLE_SUB = Path("output/Duple_Substituted.jsonl")
OUT_PROSE = Path("output/Prose_And_Editorial_Noise.jsonl")
OUT_EPICS_TXT = Path("output/Continuous_Epics_Summary.txt")
OUT_CANDIDATES_JSONL = Path("output/NonDuple_Candidate_Poems.jsonl")
OUT_CANDIDATES_TXT = Path("output/NonDuple_Candidate_Poems.txt")

KNOWN_CONTINUOUS_GIDS = {
    "19", "20", "58", "2039",
    "8187", "1365", "28591", "2620", "23972", "1304",
    "24869", "34237", "2619", "937", "30501", "1287",
    "1852", "30599", "6652",
}

HIGH_VOLUME_BOOK_THRESHOLD = 75
CLUSTER_MAX_LINE_GAP = 16
ROMAN_RE = re.compile(r"^[IVXLCDM]+\.?$")
SMALL_TITLE_WORDS = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "yet", "so",
    "in", "on", "at", "to", "from", "by", "of", "with", "as", "into",
}


def clean_text(s: str) -> str:
    try:
        return s.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def load_pg_catalog() -> dict:
    catalog = {}
    target = CACHE_CATALOG_CSV if CACHE_CATALOG_CSV.exists() else (CACHE_CATALOG_GZ if CACHE_CATALOG_GZ.exists() else None)
    if not target:
        return catalog
    opener = (lambda p: p.open("r", encoding="utf-8", errors="replace")) if target == CACHE_CATALOG_CSV else (lambda p: gzip.open(p, "rt", encoding="utf-8", errors="replace"))
    with opener(target) as f:
        for row in csv.DictReader(f):
            gid = (row.get("Text#") or "").strip()
            if gid:
                title = " ".join((row.get("Title") or "").split())
                author = " ".join((row.get("Authors") or "").split())
                catalog[gid] = f"{title} - {author}" if author else title
    return catalog


def is_likely_prose(block: dict) -> bool:
    lines = block.get("lines", [])
    syls = block.get("syllable_lengths", [])
    if not lines or not syls:
        return True
    avg_syl = sum(syls) / len(syls)
    lowercase_starts = sum(1 for ln in lines if ln.lstrip(' "\'([`') and ln.lstrip(' "\'([`')[0].islower())
    mid_line_periods = sum(1 for ln in lines if re.search(r"[a-z]{3,}\.\s+[A-Z]", ln))
    if avg_syl >= 15.0 and (lowercase_starts >= 2 or mid_line_periods >= 1):
        return True
    if lowercase_starts >= 3 and avg_syl >= 13.0:
        return True
    return False


def is_poem_heading(line: str) -> bool:
    s = clean_text(line).strip().strip("_*\"'")
    if not s or len(s) > 70 or re.search(r"[,;:!?\-\u2014]$", s):
        return False
    words = s.split()
    if not (1 <= len(words) <= 8):
        return False
    if ROMAN_RE.match(s):
        return True
    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 4 and s.isupper():
        return True
    if words[0][0].isupper():
        content_words = [w.strip(".,'\"()[]") for w in words[1:]]
        content_words = [w for w in content_words if w and w.lower() not in SMALL_TITLE_WORDS]
        if content_words and all(w[0].isupper() for w in content_words):
            return True
    return False


def build_local_title_index(needed_gids: set, target_lines_by_gid: dict):
    book_banners = defaultdict(list)
    nearest_headers = {}
    if not CORPUS_FILE.exists():
        return book_banners, nearest_headers
    sorted_targets = {gid: sorted(lines) for gid, lines in target_lines_by_gid.items()}
    target_idx = defaultdict(int)
    last_header_by_gid = {}
    seen_lines_per_gid = defaultdict(int)
    with gzip.open(CORPUS_FILE, "rt", encoding="utf-8", errors="replace") as f:
        for global_line_num, raw in enumerate(f, 1):
            rec = json.loads(raw)
            gid = str(rec.get("gid", ""))
            if gid not in needed_gids:
                continue
            text = clean_text(rec.get("s", "")).strip()
            seen_lines_per_gid[gid] += 1
            if seen_lines_per_gid[gid] <= 12 and text and len(book_banners[gid]) < 3:
                book_banners[gid].append(text)
            if is_poem_heading(text):
                last_header_by_gid[gid] = text
            t_list = sorted_targets.get(gid)
            if t_list:
                idx = target_idx[gid]
                while idx < len(t_list) and t_list[idx] <= global_line_num:
                    nearest_headers[(gid, t_list[idx])] = last_header_by_gid.get(gid, "(No header detected)")
                    idx += 1
                target_idx[gid] = idx
    return book_banners, nearest_headers
def main():
    low_parity_blocks = []
    duple_sub_count = 0
    prose_count = 0

    with INPUT_FILE.open("r", encoding="utf-8") as fin, \
         OUT_DUPLE_SUB.open("w", encoding="utf-8") as f_dup, \
         OUT_PROSE.open("w", encoding="utf-8") as f_prose:

        for raw in fin:
            block = json.loads(raw)
            if block["parity_ratio"] > 0.54:
                f_dup.write(raw)
                duple_sub_count += 1
            elif is_likely_prose(block):
                f_prose.write(raw)
                prose_count += 1
            else:
                low_parity_blocks.append(block)

    gid_counts = Counter(b["gid"] for b in low_parity_blocks)
    epic_gids = {
        gid for gid, cnt in gid_counts.items()
        if gid in KNOWN_CONTINUOUS_GIDS or cnt >= HIGH_VOLUME_BOOK_THRESHOLD
    }

    epic_blocks_by_gid = defaultdict(list)
    poem_blocks_by_gid = defaultdict(list)

    for b in low_parity_blocks:
        if b["gid"] in epic_gids:
            epic_blocks_by_gid[b["gid"]].append(b)
        else:
            poem_blocks_by_gid[b["gid"]].append(b)

    clusters = []
    for gid, blocks in sorted(poem_blocks_by_gid.items(), key=lambda x: int(x[0]) if x[0].isdigit() else x[0]):
        blocks.sort(key=lambda b: b["start_line"])
        curr = [blocks[0]]
        for b in blocks[1:]:
            if b["start_line"] - curr[-1]["start_line"] <= CLUSTER_MAX_LINE_GAP:
                curr.append(b)
            else:
                clusters.append(curr)
                curr = [b]
        clusters.append(curr)

    clusters.sort(
        key=lambda c: (-len(c), int(c[0]["gid"]) if c[0]["gid"].isdigit() else 999999, c[0]["start_line"])
    )

    print("Resolving book titles and nearest poem headers from local corpus...")
    pg_catalog = load_pg_catalog()
    needed_gids = set(epic_blocks_by_gid.keys()) | {c[0]["gid"] for c in clusters}
    target_lines_by_gid = defaultdict(set)
    for c in clusters:
        target_lines_by_gid[c[0]["gid"]].add(c[0]["start_line"])

    book_banners, nearest_headers = build_local_title_index(needed_gids, target_lines_by_gid)

    def format_book_label(gid: str) -> str:
        if gid in pg_catalog:
            return pg_catalog[gid]
        banner = " / ".join(book_banners.get(gid, []))
        return banner if banner else "(Book title not in opening lines)"

    with OUT_EPICS_TXT.open("w", encoding="utf-8") as f_epics:
        f_epics.write(f"=== CONTINUOUS / HIGH-VOLUME WORKS ({len(epic_blocks_by_gid)} books) ===\n\n")
        for gid, blocks in sorted(epic_blocks_by_gid.items(), key=lambda x: -len(x[1])):
            blocks.sort(key=lambda b: b["start_line"])
            sample = blocks[0]["lines"]
            f_epics.write(f"GID: {gid} | {format_book_label(gid)}\n")
            f_epics.write(f"Low-Parity Blocks: {len(blocks)} | Sample at line {blocks[0]['start_line']}:\n")
            for ln in sample:
                f_epics.write(f"    {clean_text(ln)}\n")
            f_epics.write("\n")

    multi_block_count = sum(1 for c in clusters if len(c) >= 2)
    with OUT_CANDIDATES_JSONL.open("w", encoding="utf-8") as f_cjson, \
         OUT_CANDIDATES_TXT.open("w", encoding="utf-8") as f_ctxt:

        f_ctxt.write(
            f"=== NON-DUPLE CANDIDATE POEM CLUSTERS ({len(clusters)} total | "
            f"{multi_block_count} multi-stanza) ===\n\n"
        )
        for idx, cluster in enumerate(clusters, 1):
            gid = cluster[0]["gid"]
            start_ln = cluster[0]["start_line"]
            end_ln = cluster[-1]["start_line"] + 3
            avg_syls = round(
                sum(sum(b["syllable_lengths"]) / len(b["syllable_lengths"]) for b in cluster) / len(cluster), 1
            )
            book_label = format_book_label(gid)
            poem_header = nearest_headers.get((gid, start_ln), "(No header detected)")
            cleaned_sample = [clean_text(ln) for ln in cluster[0]["lines"]]

            record = {
                "cluster_id": idx,
                "gid": gid,
                "book_info": book_label,
                "nearest_poem_header": poem_header,
                "start_line": start_ln,
                "end_line": end_ln,
                "block_count": len(cluster),
                "avg_syllables": avg_syls,
                "sample_lines": cleaned_sample,
            }
            f_cjson.write(json.dumps(record) + "\n")

            f_ctxt.write(
                f"[{idx}] GID: {gid} | Blocks: {len(cluster)} | Avg Syls: {avg_syls} | Lines {start_ln}-{end_ln}\n"
            )
            f_ctxt.write(f"    Book: {book_label}\n")
            f_ctxt.write(f"    Poem Header: {poem_header}\n")
            for ln in cleaned_sample:
                f_ctxt.write(f"    > {ln}\n")
            f_ctxt.write("\n")

    print("=== UPGRADED TRIAGE SUMMARY ===")
    print(f"  Duple_Substituted (>0.54):          {duple_sub_count:,} blocks")
    print(f"  Prose_And_Editorial_Noise:          {prose_count:,} blocks")
    print(f"  Continuous_Epics_Summary:           {len(epic_blocks_by_gid):,} books ({sum(len(v) for v in epic_blocks_by_gid.values()):,} blocks)")
    print(f"  Total Candidate Poem Clusters:      {len(clusters):,} clusters ({sum(len(c) for c in clusters):,} blocks)")
    print(f"  Multi-Stanza Clusters (>=2 blocks): {multi_block_count:,} clusters")


if __name__ == "__main__":
    main()




