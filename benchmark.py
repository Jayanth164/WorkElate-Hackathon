"""Run from Mira. Retain only aggregate measurements and output hashes."""
import csv
import hashlib
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(script, folder, output):
    with output.open('wb') as stream:
        start = time.perf_counter()
        pid = os.posix_spawn(sys.executable, [sys.executable, script, str(folder)],
                             os.environ, file_actions=[(os.POSIX_SPAWN_DUP2, stream.fileno(), 1)])
        _, status, usage = os.wait4(pid, 0)
        elapsed = time.perf_counter() - start
    if status:
        raise RuntimeError(f'{script} failed with status {status}')
    rss = usage.ru_maxrss / (1048576 if sys.platform == 'darwin' else 1024)
    return elapsed, usage.ru_utime, usage.ru_stime, rss


def run(script, filename):
    datasets = []
    for size, ref in [('1000', 'pilot.jsonl'), ('10000', 'rollout.jsonl')]:
        folder = Path('data') / size / 'shuttle'
        files = [folder / (name + '.jsonl') for name in
                 ('staff', 'aliases', 'mail', 'dispatch', 'notes', 'questions')]
        counts = []
        for path in files:
            with path.open('rb') as f:
                counts.append(sum(bool(line.strip()) for line in f))
        print(size, sum(counts), counts[-1], sum(f.stat().st_size for f in files))
        datasets.append((folder, size, digest(Path(ref)), counts[-1], sum(counts)))
    metrics = ['wall_s', 'user_s', 'sys_s', 'rss_MiB', 'questions_s', 'records_s']
    with tempfile.TemporaryDirectory(dir='.') as tmp, open(filename, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['size', 'run', *metrics, 'sha256'])
        for i in range(11):  # round zero warms both datasets
            for folder, size, expected, questions, records in datasets:
                path = Path(tmp) / 'answers'
                wall, user, system, rss = measure(script, folder, path)
                if digest(path) != expected:
                    raise ValueError(f'Output changed for {size}, round {i}')
                if i:
                    writer.writerow([size, i, wall, user, system, rss, questions/wall,
                                     records/wall, expected])
    with open(filename) as f:
        rows = list(csv.DictReader(f))
    for _, size, *_ in datasets:
        for metric in metrics:
            values = [float(r[metric]) for r in rows if r['size'] == size]
            print(size, metric, *(round(fn(values), 5) for fn in
                                  (min, statistics.median, statistics.mean, max, statistics.stdev)))


if __name__ == '__main__':
    run(*sys.argv[1:])
