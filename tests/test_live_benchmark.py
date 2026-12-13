import unittest
from unittest.mock import patch

import live_benchmark as bench


class InstrumentationTests(unittest.TestCase):
    def test_reader_counts_only_consumed_records_and_restores(self):
        with patch.object(bench.s, 'read', return_value=iter([1, 2])) as original:
            with bench.observe(bench.s) as counts:
                rows = bench.s.read(None, 'mail')
                self.assertEqual(counts['rows'], 0)
                next(rows)
                self.assertEqual(dict(counts), dict(calls=1, rows=1, mail_rows=1))
            self.assertIs(bench.s.read, original)

    def test_count_visits_separately_from_file_reads(self):
        with bench.observe(bench.s) as counts:
            bucket = bench.CountedBucket([1, 2], counts)
            next(iter(bucket))
            self.assertEqual(counts['passage_visits'], 1)
            self.assertEqual(counts['rows'], 0)

    def test_summary_sample_deviation(self):
        stats = bench.summarize([{'x': v} for v in (1, 2, 3)])
        self.assertEqual(stats['x'], dict(min=1, median=2, mean=2, max=3, sample_sd=1))
