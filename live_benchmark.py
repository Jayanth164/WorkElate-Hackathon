"""Live mail experiment. Default verification performs no timing."""
import argparse
from collections import Counter
from copy import deepcopy
from contextlib import contextmanager
import fcntl
import gc
import hashlib
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch

import baseline
import starter as s

ROOT = Path(__file__).resolve().parent
# Question, inserted mail, prior winner, final winner. D/E replay B on the full snapshot.
CASES = {
    '1000': {
        'A': ('x58d0c7e1e480', 'xf46a2355d53a', 'x1d58565ac25e', 'xf46a2355d53a'),
        'B': ('xb9e1dab8fe5c', 'x52965df424b7', 'x67145ba08f58', 'x52965df424b7'),
        'C': ('xb9e1dab8fe5c', 'x4911570b38bf', 'x52965df424b7', 'x52965df424b7'),
        'F': ('x2450ead0cad4', 'x16ba2c7289cd', 'x8cc1ffc0a221', 'x8cc1ffc0a221'),
    },
    '10000': {
        'A': ('x22d120686c14', 'xc4cb4683fce5', 'xbfa5eb6ae5ac', 'xc4cb4683fce5'),
        'B': ('xfac298e0d944', 'x73700d6580f4', 'x2c9416222229', 'x73700d6580f4'),
        'C': ('xfac298e0d944', 'x348f7ccda7db', 'x73700d6580f4', 'x73700d6580f4'),
        'F': ('x7d0d8e1ba28c', 'xd52d9dc66f27', 'xe9620d26df0a', 'xe9620d26df0a'),
    },
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def snapshot(folder, withheld=None, module=s):
    tables = {name: module.read(folder, name) for name in s.TABLES}
    if withheld:
        tables['mail'] = (r for r in tables['mail'] if (r['org'], r['id']) != withheld)
    return tables


def materialize(tables):
    return {k: list(rows) for k, rows in tables.items()}


@contextmanager
def observe(module):
    """Count actual solver reader invocations and yields, outside latency trials."""
    counts = Counter(calls=0, rows=0, mail_rows=0)
    original = module.read

    def read(folder, name):
        counts['calls'] += 1
        rows = original(folder, name)

        def consume():
            for row in rows:
                counts['rows'] += 1
                counts[name + '_rows'] += 1
                yield row
        return consume()

    with patch.object(module, 'read', read):
        yield counts


class CountedBucket(list):
    def __init__(self, bucket, counts):
        super().__init__(bucket)
        self.counts = counts

    def __iter__(self):
        for item in super().__iter__():
            self.counts['passage_visits'] += 1
            yield item


def metadata(ctx):
    return sum(map(len, ctx['tickets_by_recipient'].values()))


def trial(size, case, mode):
    folder = ROOT / 'data' / size / 'shuttle'
    qid, mid, prior, winner = CASES[size].get(case, CASES[size]['B'])
    expected = {'D': 'duplicate', 'E': 'conflict'}.get(case, 'accepted')
    q = next(q for q in s.read(folder, 'questions') if q['id'] == qid)
    event = next(m for m in s.read(folder, 'mail') if m['id'] == mid and m['org'] == q['org'])
    if case == 'E':
        event['body'] += '\nsynthetic conflict'
    withheld = (q['org'], mid) if expected == 'accepted' else None
    result = {}
    if mode == 'alloc':
        tracemalloc.start()
        gc.collect()
        base = tracemalloc.get_traced_memory()[0]
    if mode == 'rss':
        result['before_prepare_peak_MiB'] = rss()

    ctx = s.prepare(snapshot(folder, withheld))
    if mode == 'alloc':
        gc.collect()
        prepared = tracemalloc.get_traced_memory()[0]
        result['prepared_bytes'] = prepared - base
    if mode == 'latency':
        started = perf_counter_ns()
    before = s.answer(q, ctx)
    if mode == 'latency':
        result['before_answer_ns'] = perf_counter_ns() - started
    require(before['passage']['mail'] == (prior if withheld else winner), 'initial winner')
    if mode == 'verify':
        initial = metadata(ctx)
        saved = deepcopy(before)
        def business_state():
            return {k: v for k, v in ctx.items() if k != 'update_metrics'}
        if not withheld:
            original = deepcopy(business_state())
        with observe(s) as counts:
            status = s.apply_update(ctx, 'mail', event)
            if not withheld:
                require(original == business_state(), 'duplicate/conflict mutated state')
            key = (q['org'], before['identity']['staff'])
            ctx['tickets'][key] = CountedBucket(ctx['tickets'][key], counts)
            after = s.answer(q, ctx)
        require(before == saved, 'previous answer changed')
        total = metadata(ctx)
        require(total == initial + int(bool(withheld)), 'metadata growth')
        require(counts['calls'] == 0, 'unexpected incremental reader call')
        metrics = ctx['update_metrics']['mail']
        result.update(live=dict(counts), aliases_examined=metrics['alias_candidates'],
                      metadata_before=initial, metadata_after=total)
        if case == 'F':
            matches = [(owner, proof['alias']) for owner, rows in ctx['tickets'].items()
                       for _, _, proof in rows if proof['mail'] == mid]
            alias = {'1000': 'x1e6047f5240a', '10000': 'xbf084bafce66'}[size]
            require(matches == [(('TW', 'U00192'), alias)], 'transfer ownership')
        with observe(baseline) as reads:
            ref = baseline.prepare(materialize(snapshot(folder, module=baseline)))
            require(baseline.answer(q, ref) == after, 'disk baseline mismatch')
        result['file_rebuild'] = dict(reads)
        require(s.answer(q, s.prepare(snapshot(folder))) == after, 'fresh mismatch')
        if case in 'CDEF':
            require(before == after, 'unexpected answer change')
    elif mode == 'latency':
        start = perf_counter_ns()
        status = s.apply_update(ctx, 'mail', event)
        split = perf_counter_ns()
        after = s.answer(q, ctx)
        end = perf_counter_ns()
        result.update(update_ns=split-start, answer_ns=end-split, combined_ns=end-start)
        if withheld:
            tables = materialize(snapshot(folder))
            start = perf_counter_ns()
            rebuilt = s.prepare(tables)
            ref = s.answer(q, rebuilt)
            result['memory_rebuild_answer_ns'] = perf_counter_ns() - start
            require(ref == after, 'memory rebuild mismatch')
            del rebuilt, tables
            start = perf_counter_ns()
            rebuilt = baseline.prepare(materialize(snapshot(folder, module=baseline)))
            ref = baseline.answer(q, rebuilt)
            result['file_baseline_answer_ns'] = perf_counter_ns() - start
            require(ref == after, 'file baseline mismatch')
    else:
        if mode == 'alloc':
            gc.collect()
            pre = tracemalloc.get_traced_memory()[0]
        status = s.apply_update(ctx, 'mail', event)
        after = s.answer(q, ctx)
        if mode == 'rss':
            result['process_peak_MiB'] = rss()
        else:
            gc.collect()
            post = tracemalloc.get_traced_memory()[0]
            del ctx['tickets_by_recipient']
            gc.collect()
            remaining = tracemalloc.get_traced_memory()[0]
            tracemalloc.stop()
            result.update(update_and_answer_retained_bytes=post-pre,
                          recipient_released_bytes=post-remaining)
    require(status == expected and after['passage']['mail'] == winner, 'unexpected outcome')
    return result


def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1048576 if sys.platform == 'darwin' else 1024)


def summarize(rows):
    return {k: dict(zip(('min', 'median', 'mean', 'max', 'sample_sd'),
                        (fn([row[k] for row in rows]) for fn in
                         (min, statistics.median, statistics.mean, max, statistics.stdev))))
            for k in rows[0]}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('mode', nargs='?', choices=['verify', 'latency', 'alloc', 'rss'], default='verify')
    cli.add_argument('--size', choices=CASES)
    cli.add_argument('--case', choices=list('ABCDEF'))
    cli.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.worker:
        print(json.dumps(trial(args.size, args.case, args.mode)))
        return
    with Path(__file__).open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for size in ([args.size] if args.size else CASES):
            folder = ROOT / 'data' / size / 'shuttle'
            hashes = {k: hashlib.sha256((folder / (k+'.jsonl')).read_bytes()).hexdigest()
                      for k in s.TABLES + ['questions']}
            print(json.dumps(dict(size=size, platform=platform.platform(), python=sys.version,
                                  cpu=platform.processor(), sha256=hashes)), flush=True)
            for case in args.case or 'ABCDEF':
                def worker(mode):
                    return json.loads(subprocess.check_output(
                        [sys.executable, '-B', __file__, mode, '--worker', '--size', size, '--case', case]))
                audit = worker('verify')
                print(json.dumps(dict(size=size, case=case, verify=audit)), flush=True)
                if args.mode != 'verify':
                    worker(args.mode)
                    rows = [worker(args.mode) for _ in range(10)]
                    print(json.dumps(dict(size=size, case=case, mode=args.mode,
                                          samples=rows, summary=summarize(rows))), flush=True)


if __name__ == '__main__':
    main()
