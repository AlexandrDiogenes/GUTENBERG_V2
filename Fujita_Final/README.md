
# Fujita_Final
Fujita v4 - final, reliable CSVs for all meters. One script, one outputs folder, no one-off scripts.
## What this is
Final scan output from Fujita v4 (run_scan.py, formerly upgrade_all_v4.py).
Each row is one cluster. Clusters are NOT poems. Poems = distinct gid.
Do NOT use output/spectrometer_peels/4_Residual_Anapestic_Pool.jsonl as final output.
That file is a Gate-1 input pool (1465 rows, 546 gid), not a Fujita final.
## File list
- outputs/AllButIambic.csv - 8644 rows, 718 distinct gid. meter_label column gives meter per row.
- outputs/Iambic.csv - 23337 rows, 928 distinct gid. meter_label column gives meter per row.
- run_scan.py - one script to produce new scans. Fujita v4, renamed, not rewritten.
- single_poem/README.md - separate, optional project: scan of an individual poem.
Total final rows: 31981
## Columns
- cluster_id - WARNING: blank in many rows. Do NOT use as unique key.
- meter_label - meter assigned by v4 for this cluster.
- fujita_grade - final grade: M0, M1, M2, M3, M4, MH.
- gate1_pct - Gate-1 score percent.
- final_pct - final score percent.
- has_onset_flier - Yes/No.
- reprint_count - reprint / duplicate copies seen.
- gid - poem ID. Distinct gid = distinct poems.
- poem_header - nearest header. (No header detected) = header-detection gap, not copy error.
- book_info - source pool, e.g. Anapestic_Pool.
- start_line / end_line - corpus line range.
- block_count - NOT always 5. Mostly 2, range 1-19. Do not assume 5.
- avg_syllables - average syllables per line.
- first_line - first line text. Copy rule: corpus start_line + 1 = first_line.
- fujita_gate1_provisional - provisional grade from Gate-1.
## Known limits
- M0 and M1 are as often simply problematic for this version of the scanning program as it is of poor meter.
- Provisional to final is unstable. Do not treat M0/M1 as poem verdict.
    - AllButIambic: 4994 / 8644 rows changed provisional to final.
    - Iambic: 19494 / 23337 rows changed provisional to final.
- M0/M1 dominate: AllButIambic M0 7220 + M1 1106; Iambic M0 9896 + M1 8451.
- Duplicate_Reprint: 4926 rows total. Filter out before counting poems.
## How to re-run
python run_scan.py
## Verification
Batch verification: all 31981 rows checked against corpus, failures: 0.
Rule: corpus start_line + 1 == first_line (whitespace-normalised). Only failures printed.
