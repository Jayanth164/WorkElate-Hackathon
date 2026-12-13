"""Separate instrumented replay of starter.main. Times overlap where noted."""
from collections import Counter
from functools import wraps
from pathlib import Path
import sys
from time import perf_counter_ns as clock

import starter

times = Counter()
original_read = starter.read


def read(folder, name):
    rows = original_read(folder, name)
    while True:
        t = clock()
        row = next(rows, None)
        times['load'] += clock() - t
        if row is None:
            break
        yield row


def timed(fn, label):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        t = clock()
        loaded = times['load']
        value = fn(*args, **kwargs)
        times[label] += clock() - t - (times['load'] - loaded)
        return value
    return wrapper


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    t = clock()
    for name in starter.TABLES + ['questions']:
        with (folder / (name + '.jsonl')).open(encoding='utf-8') as f:
            for line in f:
                pass
    times['standalone_read_lines'] = clock() - t
    starter.read = read
    starter.prepare = timed(starter.prepare, 'prepare')
    starter.parse_timestamp = timed(starter.parse_timestamp, 'nested_timestamp')
    starter.json.dumps = timed(starter.json.dumps, 'serialize')
    starter.print = timed(print, 'print')
    original_answer = starter.answer

    @wraps(original_answer)
    def answer(*args):
        if not times['hooked']:
            for name in ('resolve_alias', 'resolve_passage', 'resolve_decision', 'resolve_note'):
                setattr(starter, name, timed(getattr(starter, name), name))
            times['hooked'] = 1
        return original_answer(*args)

    starter.answer = answer
    starter.main()
    sys.stdout.flush()
    print(folder, {k: round(v/1e6, 2) for k, v in times.items() if k != 'hooked'},
          file=sys.stderr)
