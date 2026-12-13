# Live mail results · Milestone 12B

Apple M4 Pro Mac16,8 · 24 GiB · macOS 27.0.1 arm64 · Python 3.13.7. Battery power at 60% and system memory free indicator at 38% during preflight. No other benchmark process was detected. One discarded warm-up and ten fresh sequential workers per case and mode. No outliers removed. See live-summary.csv for n, min, median, mean, max and sample SD per metric. Files live-{latency,alloc,rss}.jsonl contain all raw samples. The verification records and six SHA-256 hashes per dataset matched across modes.

## Latency

Medians in µs for the first four timings, ms for both rebuilds. Ratios are medians of paired rebuild-plus-answer divided by update-plus-answer. D and E have no accepted insertion. The first answer precedes the change and the second can benefit from warmed code and data. Cancellation can skip decision and note processing. Ratios compare elapsed costs for equivalent final answers on these fixed snapshots only.

| Size | Case | Update | Before | After | Combined | RAM rebuild | File rebuild | RAM × | File × |
|---|---|---|---|---|---|---|---|---|---|
| 1000 | A Board | 47.125 | 24.98 | 15.416 | 63.062 | 68.881 | 47.622 | 1133 | 790 |
| 1000 | B Cancel | 46.479 | 21.312 | 6.958 | 53.5 | 67.68 | 46.917 | 1278 | 899 |
| 1000 | C Delayed | 43.271 | 11.125 | 6.833 | 49.77 | 67.78 | 47.519 | 1351 | 954 |
| 1000 | D Replay | 29.854 | 11.251 | 6.479 | 36.729 | — | — | — | — |
| 1000 | E Conflict | 29.0 | 12.334 | 6.875 | 36.103 | — | — | — | — |
| 1000 | F Transfer | 44.375 | 19.395 | 12.749 | 57.395 | 65.528 | 46.834 | 1172 | 857 |
| 10000 | A Board | 49.959 | 31.188 | 19.395 | 67.562 | 762.171 | 529.533 | 11360 | 7891 |
| 10000 | B Cancel | 48.521 | 26.77 | 7.167 | 55.563 | 764.801 | 527.929 | 13687 | 9349 |
| 10000 | C Delayed | 44.25 | 16.145 | 6.979 | 51.209 | 775.327 | 524.531 | 15103 | 10099 |
| 10000 | D Replay | 36.813 | 20.145 | 7.479 | 44.126 | — | — | — | — |
| 10000 | E Conflict | 34.604 | 20.146 | 7.438 | 42.291 | — | — | — | — |
| 10000 | F Transfer | 58.416 | 30.271 | 13.729 | 74.291 | 791.733 | 547.388 | 10758 | 7791 |

## Traced Python memory

Median retained allocations. The event delta includes the answer and metrics. Recipient memory estimates exclusive bytes released after deleting that index and collecting garbage.

| Size | Case | Prepared MiB | Event delta B | Recipient MiB |
|---|---|---|---|---|
| 1000 | A Board | 8.51 | 1888.0 | 0.831 |
| 1000 | B Cancel | 8.51 | 1919.0 | 0.831 |
| 1000 | C Delayed | 8.51 | 2051.0 | 0.831 |
| 1000 | D Replay | 8.511 | 998.0 | 0.831 |
| 1000 | E Conflict | 8.511 | 998.0 | 0.831 |
| 1000 | F Transfer | 8.51 | 1960.0 | 0.831 |
| 10000 | A Board | 84.005 | 2032.0 | 8.156 |
| 10000 | B Cancel | 84.005 | 1920.0 | 8.156 |
| 10000 | C Delayed | 84.005 | 1980.0 | 8.156 |
| 10000 | D Replay | 84.006 | 998.0 | 8.156 |
| 10000 | E Conflict | 84.006 | 998.0 | 8.156 |
| 10000 | F Transfer | 84.005 | 1960.0 | 8.156 |

## Process peaks

Median untraced worker lifetime high-water marks in MiB. The paired difference includes preparation, update and answering. It cannot isolate one event.

| Size | Case | Before preparation | After answer | Paired increase |
|---|---|---|---|---|
| 1000 | A Board | 32.664 | 41.734 | 9.062 |
| 1000 | B Cancel | 32.797 | 41.906 | 9.07 |
| 1000 | C Delayed | 32.82 | 41.922 | 9.07 |
| 1000 | D Replay | 32.836 | 41.914 | 9.102 |
| 1000 | E Conflict | 32.742 | 41.875 | 9.117 |
| 1000 | F Transfer | 32.711 | 41.703 | 9.062 |
| 10000 | A Board | 32.711 | 128.633 | 95.891 |
| 10000 | B Cancel | 32.789 | 128.656 | 95.891 |
| 10000 | C Delayed | 32.797 | 128.844 | 96.062 |
| 10000 | D Replay | 32.766 | 128.695 | 95.914 |
| 10000 | E Conflict | 32.719 | 128.805 | 95.992 |
| 10000 | F Transfer | 32.734 | 128.633 | 95.883 |

## Untimed audit

| Size | Case | Aliases | Passage visits | Metadata before | After | Live calls | Live rows | File calls | File rows |
|---|---|---|---|---|---|---|---|---|---|
| 1000 | A | 1 | 5 | 3214 | 3215 | 0 | 0 | 5 | 11598 |
| 1000 | B | 1 | 4 | 3214 | 3215 | 0 | 0 | 5 | 11598 |
| 1000 | C | 1 | 4 | 3214 | 3215 | 0 | 0 | 5 | 11598 |
| 1000 | D | 0 | 4 | 3215 | 3215 | 0 | 0 | 5 | 11598 |
| 1000 | E | 0 | 4 | 3215 | 3215 | 0 | 0 | 5 | 11598 |
| 1000 | F | 2 | 3 | 3214 | 3215 | 0 | 0 | 5 | 11598 |
| 10000 | A | 1 | 5 | 32132 | 32133 | 0 | 0 | 5 | 115908 |
| 10000 | B | 1 | 4 | 32132 | 32133 | 0 | 0 | 5 | 115908 |
| 10000 | C | 1 | 4 | 32132 | 32133 | 0 | 0 | 5 | 115908 |
| 10000 | D | 0 | 4 | 32133 | 32133 | 0 | 0 | 5 | 115908 |
| 10000 | E | 0 | 4 | 32133 | 32133 | 0 | 0 | 5 | 115908 |
| 10000 | F | 2 | 3 | 32132 | 32133 | 0 | 0 | 5 | 115908 |

Five source tables are read for the file reference. The sixth hashed file supplies the question in setup. File totals include the restored record for accepted events. D/E file reads validate unchanged answers only. Reader calls count application access and say nothing about physical disk activity or page faults.

## Interpretation and checks

All 80 accepted-event pairs favored incremental processing against both rebuilds. Fixed order, warm caches and the cost of recreating update tracking in the RAM path limit generalization. The file baseline lacks that tracking. The largest relative median gap occurred on delayed boarding, where cancellation remained in force. Rollout transfer reached 305.2 µs combined, so avoid tail predictions. All 120 second answers were quicker than the first, including unchanged cases. Order confounds causal attribution. Retain the current implementation.

Milestone 6 baseline and entry median full batch seconds were 0.165527 and 0.158118 for pilot, 0.751526 and 0.737440 for rollout. Those runs include startup, every question and output. Direct ratios to single live operations and comparisons of differently instrumented RSS are inappropriate.

Only live_benchmark.py changed in existing code. It now times the first answer and checks prior answers plus duplicate/conflict state excluding metrics during verification. All 12 audits compared all four groups with fresh and baseline preparation. Post-run tests passed 149/149. Official checks passed 20/20 per size with zero missing and unchanged batch hashes. No earlier six-file input manifest was present for retrospective byte verification. Fresh batch output hashes matched before measurement and live-inputs.sha256 remained stable throughout.

## Reproduce from Mira

Use fresh output names to preserve raw samples.

    shasum -a 256 -c live-inputs.sha256
    python3 -B live_benchmark.py verify > repeat-verify.jsonl
    python3 -B live_benchmark.py latency > repeat-latency.jsonl
    python3 -B live_benchmark.py alloc > repeat-alloc.jsonl
    python3 -B live_benchmark.py rss > repeat-rss.jsonl
    python3 -B -m unittest discover -s tests -v
    python3 -B check.py shuttle 1000 pilot.jsonl
    python3 -B check.py shuttle 10000 rollout.jsonl
    shasum -a 256 pilot.jsonl rollout.jsonl

## Independent audit · Milestone 12C

- The raw files contain 36 distinct size/case/mode groups of ten observations each, totaling 360. Each mode covers A–F at both sizes. The controller discards one worker result before collecting each group. This accounts for 36 warm-ups by construction. No warm-up logs or per-worker identifiers survive for separate provenance checks.
- Independently sorting each series, averaging its two central values and computing variance with divisor nine reproduced all 164 CSV rows (92 latency, 36 allocation, 36 RSS), including counts, extrema, means and sample SD. Embedded summaries and all 48 displayed data rows agreed. All 120 combined observations equal update plus subsequent answer exactly in ns.
- Four accepted cases × two sizes × ten repetitions give 80 matched triples, hence 80 comparisons per rebuild method and 160 individual comparisons. Ratios use each worker's rebuild time divided by that worker's combined time before taking the median. For rollout cancellation the file ratio rounds to 9,349×. Dividing the two displayed medians would give about 9,501× and answers a different question.
- RSS differences are computed within workers. For pilot cancellation the median paired increase is 9.070 MiB, while subtracting displayed medians gives 9.109 MiB. Displayed latency uses Python rounding after conversion from ns. For example, the rollout transfer median is 74,291.5 ns, displayed as 74.291 µs due to binary floating point at a rounding boundary. No raw value required correction.
- A fresh untimed replay reproduced the saved verification file. All five source counts were also checked against actual nonblank input lines. All twelve input hashes matched the manifest and mode headers. Historical Milestone 6 summary statistics were reconstructed from both CSVs and the output hashes matched every historical row. Hardware was reconfirmed with sysctl. The archived environment headers identify the architecture, OS and Python version, without recording the CPU model or power history.
- SHA-256 for pilot.jsonl is `d15797a5e54c1ea910d146e6a764d491e0e569bd8c59de84e098e77699d0b814`.
- SHA-256 for rollout.jsonl is `9d191737ae77bd9a043485f3daab42144ed27b608c1705435945d5293c5a04b0`.
