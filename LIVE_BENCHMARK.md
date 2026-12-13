# Live mail benchmark protocol

README “Bring to the demo”, GUIDE “Run it” and SUBMISSION “Performance” require both sizes on one machine, a baseline, full batch time including loading and output, peak memory, the cost of repeating a question after a change, rereads and duplicate behavior. They set no latency threshold. Keep the full batch results separate from the following proposed experiment.

## Fixed fixtures

Each cell gives question / event / initial winning mail / final winning mail. All questions are at 09:00 IST on 14 December 2026. Use all five original source tables. For A, B, C and F exclude only the indicated TW mail from initial preparation, then deliver it unchanged. The complete original snapshot is the reference after delivery.

| Case | Pilot | Rollout |
|---|---|---|
| A boarding | x58d0c7e1e480 / xf46a2355d53a / x1d58565ac25e / xf46a2355d53a | x22d120686c14 / xc4cb4683fce5 / xbfa5eb6ae5ac / xc4cb4683fce5 |
| B cancellation | xb9e1dab8fe5c / x52965df424b7 / x67145ba08f58 / x52965df424b7 | xfac298e0d944 / x73700d6580f4 / x2c9416222229 / x73700d6580f4 |
| C boarding received 09:04 | xb9e1dab8fe5c / x4911570b38bf / x52965df424b7 / x52965df424b7 | xfac298e0d944 / x348f7ccda7db / x73700d6580f4 / x73700d6580f4 |
| F transfer in transit | x2450ead0cad4 / x16ba2c7289cd / x8cc1ffc0a221 / x8cc1ffc0a221 | x7d0d8e1ba28c / xd52d9dc66f27 / xe9620d26df0a / xe9620d26df0a |

D replays B on the complete snapshot. E uses the same setup and appends a newline and “synthetic conflict” to the event body in memory. Expect duplicate and conflict respectively, preserving the cancellation. Only E is synthetic. A changes boarding evidence. B clears trip, decision and note. C remains cancelled. F was sent at 07:11 before the 08:30 transfer and received at 08:58. Verify unique association with U00192 through x1e6047f5240a or xbf084bafce66 respectively despite losing the ranking.

G rebuilds after each accepted insertion. H repeats the identical question immediately after every operation. Before measurements, verify all four groups against both an independently streamed update-enabled context and the original baseline on the final snapshot. Never serialize answers or note text to benchmark logs.

## Commands from Mira

Run verification alone during 12A. The last three commands are for approved measurement work only.

    python3 -B live_benchmark.py verify
    python3 -B live_benchmark.py latency > live-latency.jsonl
    python3 -B live_benchmark.py alloc > live-alloc.jsonl
    python3 -B live_benchmark.py rss > live-rss.jsonl

Optional filters include --size 10000 --case B. Use the Milestone 6 M4 Pro with Python 3.13.7. Confirm the hardware separately, record power conditions and close competing workloads. Compare the emitted six SHA-256 input hashes per size across runs. Each controller holds an exclusive advisory lock on the script. Workers run sequentially in fresh interpreters, with one discarded warm-up per case and ten retained samples per mode. Report raw samples, min, median, arithmetic mean, max and sample standard deviation. No checker runs inside measurements.

## Boundaries and interpretation

- Milestone 6 benchmark.py times spawned batch processes through wait4, including loading, preprocessing, answering and output. Child peak RSS uses bytes on macOS and KiB on Linux. baseline.csv and entry.csv each contain ten samples per size. summary.csv aggregates them. profile_stages.py wraps calls within a single process with overlapping timestamp measurements. Neither script resets live state between updates.
- Each worker retrieves one event and question, streams the initial context and answers once before timing. perf_counter_ns brackets apply_update, the split and the subsequent answer. Combined time includes the intermediate clock read. D and E use update_ns for duplicate and conflict cost. These are first operations on newly prepared contexts, including lazy metrics initialization.
- G records two separate costs. memory_rebuild_answer_ns starts with decoded final tables and includes starter.prepare with source tracking and answer. file_baseline_answer_ns includes baseline.read, list materialization, baseline.prepare and answer from the final files. Both reuse the question. The baseline lacks update tracking. Neither includes snapshot creation, old-context teardown, question lookup, serialization or checking. Fixed order and prior reads favor warm caches. Avoid interpreting these as cold storage costs.
- Verification wraps each solver's read function to count calls and yielded source rows by table. Full-file counts include the restored event. Subtract one mail row for previously present records in accepted cases. D/E file reads are reference checks only. These counts cover application readers, not OS page faults or direct file access outside those functions. disk_rereads is initialized to zero without instrumentation.
- Mail accepted counts include filtered and unresolved events. Conflicts and invalid records also increment rejected. alias_candidates counts historical interval rows examined during mail ingestion, including early termination. passage_candidates counts scanned bucket lengths only after at least one accepted mail. Verification counts actual answer iteration separately for every case, including D/E. Metadata counts sum recipient bucket lengths, including unresolved tickets. Dispatch counters cover scanned sheets and, when a sheet wins, marshal rows after accepted dispatch. Note revocation has no analogous scan counter.
- alloc starts tracemalloc before preparation, measures retained Python bytes after preparation, then the retained delta across update and answer including metrics and the result. Afterward drop the recipient index only in the disposable worker and collect garbage. Released bytes estimate exclusive retained metadata, excluding shared objects. Small deltas include allocator noise. rss uses separate untraced worker lifetime high-water marks before preparation and after answer. These include interpreter and setup costs. Their difference cannot isolate event memory. Neither memory mode profiles rebuilds.
- One event per case and size cannot characterize tail latency or all bucket sizes. Repeat on additional fixtures before generalizing. Do not mix these measurements with historical batch speed or claim a gain without measured results.
