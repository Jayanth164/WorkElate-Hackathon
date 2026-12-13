# Mira · Shuttle decisions and live updates

**40/40 for official correctness.** Both datasets passed with all four answer groups correct on all 12,238 questions. On the 10,000-person rollout, a winning cancellation and the repeated question took **55.563 µs median** in a prepared context. Rebuilding from the five source files and answering that question took **527.929 ms median**.

Mira identifies the rider at question time and checks who owned the ticket address when the mail was sent. It ranks available tickets, checks independently selected dispatch and marshal evidence, and returns only eligible personal notes. A winning cancellation keeps its evidence and clears the trip, decision and note.

## Correctness and full batch performance

| Dataset | Official result | Missing | Baseline time | Streaming time | Baseline peak RSS | Streaming peak RSS |
|---|---:|---:|---:|---:|---:|---:|
| Pilot | 1,113/1,113 · 20/20 | 0 | 165.527 ms | 158.118 ms | 36.172 MiB | 24.102 MiB |
| Rollout | 11,125/11,125 · 20/20 | 0 | 751.526 ms | 737.440 ms | 194.328 MiB | 75.844 MiB |

The checker scores cover correctness only. Batch values are historical Milestone 6 medians over ten subprocesses per size and approach. They include startup, loading, preparation, every question and output. The original baseline materialized the inputs. The streaming entry consumed source rows incrementally. Both historical output digests match the checked files. See [baseline samples](baseline.csv), [entry samples](entry.csv) and [batch method](benchmark.py).

## Live demonstration

Pilot question `xb9e1dab8fe5c` stays fixed at 09:00 IST. With the cancellation withheld, Pass 8 gives gate 10. Inserting Pass 10 mail `x52965df424b7` retains historical alias `x8e4aa0e3884e` and cancels the trip. Pass 19 remains unavailable until 09:04. An identical replay is a no-op. A changed payload with the same scoped source ID is rejected. Both preserve business state and earlier answers.

In the transfer case, pilot mail `x16ba2c7289cd` was sent at 07:11, the address transferred at 08:30 and delivery occurred at 08:58. Only the original owner received the candidate. The audit checked its bucket even though a higher pass won. Tests also cover live dispatch, note insertion and revocation. The timings below cover mail events only.

### Single-event medians

Each cell gives **event processing / event plus repeated answer**, in µs. The event and fixed question were already available in memory.

| Mail operation | Pilot | Rollout |
|---|---:|---:|
| New boarding | 47.125 / 63.062 | 49.959 / 67.562 |
| Winning cancellation | 46.479 / 53.500 | 48.521 / 55.563 |
| Boarding received after question time | 43.271 / 49.770 | 44.250 / 51.209 |
| Exact replay | 29.854 / 36.729 | 36.813 / 44.126 |
| Same-ID conflict, synthetic payload edit | 29.000 / 36.103 | 34.604 / 42.291 |
| Address transfer in transit | 44.375 / 57.395 | 58.416 / 74.291 |

### Same cancellation, same final answer

| Dataset | Update + answer | Rebuild from decoded tables + answer | File baseline + answer |
|---|---:|---:|---:|
| Pilot | 53.500 µs | 67.680 ms | 46.917 ms |
| Rollout | 55.563 µs | 764.801 ms | 527.929 ms |

The RAM rebuild recreates update tracking. The file baseline reads and decodes five tables and omits tracking. Neither comparison repeats question lookup or batch output. All 80 accepted-event trials were quicker incrementally than either paired rebuild. See [all paired ratios and distributions](live-summary.csv) and [all scenario medians](LIVE_RESULTS.md).

**Work examined.** Across the 12 untimed audits, each incremental path visited 0–2 recipient alias rows and 3–5 passage candidates. It made zero application source-reader calls after preparation. The file reference consumed 11,598 pilot or 115,908 rollout rows in five calls, including the restored event for accepted cases. The sixth hashed input supplies the question during setup. These counters cannot establish physical disk activity.

## Memory and controls

| Winning cancellation | Pilot | Rollout |
|---|---:|---:|
| Prepared Python allocations | 8.510 MiB | 84.005 MiB |
| Estimated exclusive recipient index | 0.831 MiB | 8.156 MiB |
| Retained Python change including result and metrics | 1,919 B | 1,920 B |
| Untraced process peak before preparation | 32.797 MiB | 32.789 MiB |
| Untraced process peak after answer | 41.906 MiB | 128.656 MiB |
| Median paired peak increase | 9.070 MiB | 95.891 MiB |

Separate workers measured retained Python allocations with `tracemalloc` and lifetime peak RSS with `ru_maxrss`. Releasing the recipient index and collecting garbage estimates its exclusive footprint. Shared objects may remain. RSS growth includes preparation and cannot isolate one update. The batch process and live workers have different instrumentation and memory boundaries.

**Environment.** Apple M4 Pro, Mac16,8, 24 GiB, macOS 27.0.1 arm64, Python 3.13.7. Preflight recorded battery power. One discarded warm-up and ten fresh sequential workers per case, size and mode. Timings use `perf_counter_ns`. Correctness comparisons run outside timed intervals.

**Limits.** One fixture per case and size, fixed order and warm caches limit generalization. Second answers were quicker even on unchanged cases. The design cannot attribute this to the update alone. Rollout transfer reached 305.208 µs combined in one trial. Ten samples do not establish a tail guarantee. No solver optimization is warranted by this evidence.

## Reproduce from Mira

The first commands verify the archived results. The optional last three repeat measurements without overwriting the originals.

```sh
shasum -a 256 -c live-inputs.sha256
python3 -B -m unittest discover -s tests -v
python3 -B check.py shuttle 1000 pilot.jsonl
python3 -B check.py shuttle 10000 rollout.jsonl
shasum -a 256 pilot.jsonl rollout.jsonl
python3 -B live_benchmark.py verify
python3 -B live_benchmark.py latency > repeat-latency.jsonl
python3 -B live_benchmark.py alloc > repeat-alloc.jsonl
python3 -B live_benchmark.py rss > repeat-rss.jsonl
```

[Audit and rounding notes](LIVE_RESULTS.md#independent-audit--milestone-12c) · [Protocol](LIVE_BENCHMARK.md) · [Input hashes](live-inputs.sha256) · [Verification](live-verify.jsonl) · [Latency](live-latency.jsonl) · [Allocations](live-alloc.jsonl) · [RSS](live-rss.jsonl)
