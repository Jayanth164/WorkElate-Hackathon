import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy

from starter import answer, apply_update, prepare


AT = "2026-12-14T08:30+05:30"


class UpdateTests(unittest.TestCase):
    def setUp(self):
        login = "rider@example.test"
        self.question = dict(org="A", login=login, at=AT)
        self.tables = {
            "staff": [dict(org="A", id="s", staff="one", active=True)],
            "aliases": [dict(org="A", id="a", staff="one", email=login, start=AT, end=None)],
            "mail": [dict(org="A", id="m", sender="tickets@tamarind.example", to=login,
                          sent=AT, received=AT, body="Pass 1 | Board bus | 2026-12-14")],
            "dispatch": [dict(org="A", id="d", trip="bus", route="R1", kind="sheet",
                              day="2026-12-14", status="draft", revision=1, gate=4,
                              at=AT, access_ends=None)],
            "notes": [dict(org="A", id="n", owner="one", start=AT, text="Synthetic")],
        }
        self.ctx = prepare({k: iter(v) for k, v in self.tables.items()})
        self.new = dict(self.tables["notes"][0], id="new", text=" Private marker ")

    def state(self):
        return deepcopy({k: v for k, v in self.ctx.items() if k != "update_metrics"})

    def test_accept_and_detach(self):
        event = self.new.copy()
        self.assertEqual(apply_update(self.ctx, "notes", event), "accepted")
        event["text"] = "changed"
        key = ("notes", "A", "new")
        self.assertNotIn(key, self.ctx["pending"])
        self.assertEqual(self.ctx["notes"]["A", "one"][-1][2], self.new)
        self.assertEqual(len(self.ctx["sources"]), 6)

    def test_reordered_keys_duplicate(self):
        apply_update(self.ctx, "notes", self.new)
        replay = dict(reversed(list(self.new.items())))
        self.assertEqual(apply_update(self.ctx, "notes", replay), "duplicate")

    def test_100_replays_no_state_growth(self):
        apply_update(self.ctx, "notes", self.new)
        before = self.state()
        for _ in range(100):
            self.assertEqual(apply_update(self.ctx, "notes", self.new), "duplicate")
        self.assertEqual(before, self.state())
        self.assertEqual(self.ctx["update_metrics"], dict(accepted=1, duplicate=100, rejected=0))

    def test_prepared_records_including_filtered_draft(self):
        before = self.state()
        for table, rows in self.tables.items():
            self.assertEqual(apply_update(self.ctx, table, rows[0]), "duplicate")
        self.assertEqual(before, self.state())

    def test_organisation_scope(self):
        self.assertEqual(apply_update(self.ctx, "notes", dict(self.new, id="n", org="B")), "accepted")

    def test_table_scope(self):
        self.assertEqual(apply_update(self.ctx, "notes", dict(self.new, id="s")), "accepted")

    def test_distinct_ids_identical_business_fields(self):
        row = dict(self.tables["notes"][0], id="other")
        self.assertEqual(apply_update(self.ctx, "notes", row), "accepted")

    def test_conflicts_and_invalid_events_only_change_metrics(self):
        apply_update(self.ctx, "notes", self.new)
        before = self.state()
        for row in (dict(self.new, text=self.new["text"].strip()),
                    dict(self.new, forgot=None), dict(self.new, start="2026-12-14T03:00Z"),
                    dict(self.new, id="n")):
            self.assertEqual(apply_update(self.ctx, "notes", row), "conflict")
        self.assertEqual(apply_update(self.ctx, "notes", None), "invalid")
        self.assertEqual(self.ctx["update_metrics"]["rejected"], 5)
        self.assertEqual(before, self.state())

    def test_malformed_updates(self):
        before = self.state()
        cases = [
            ("questions", self.new), ("checks", self.new), ("unknown", self.new),
            ("notes", []), ("notes", {}), ("notes", dict(self.new, org=" ")),
            ("notes", dict(self.new, id=42)), ("notes", dict(self.new, forgot=42)),
            ("notes", dict(self.new, start="2026-12-14T08:30")),
            ("notes", dict(self.new, text=None)), ("notes", dict(self.new, extra=float("nan"))),
            ("staff", dict(self.tables["staff"][0], active=1)),
            ("staff", dict(self.tables["staff"][0], name=False)),
            ("dispatch", dict(self.tables["dispatch"][0], revision=True)),
            ("aliases", dict(self.tables["aliases"][0], end="invalid")),
            ("mail", dict(self.tables["mail"][0], body=[])),
        ]
        for table, event in cases:
            self.assertEqual(apply_update(self.ctx, table, event), "invalid")
        self.assertEqual(before, self.state())
        self.assertEqual(self.ctx["update_metrics"]["rejected"], len(cases))

    def test_context_isolation(self):
        other = prepare(self.tables)
        apply_update(self.ctx, "notes", self.new)
        self.assertFalse(other["pending"])
        self.assertEqual(other["update_metrics"]["accepted"], 0)
        self.assertEqual(apply_update(other, "notes", self.new), "accepted")

    def test_answers_are_detached(self):
        old = answer(self.question, self.ctx)
        before = deepcopy(old)
        apply_update(self.ctx, "notes", self.new)
        self.assertEqual(old, before)
        current = answer(self.question, self.ctx)
        self.assertIsNone(current["note"])  # Distinct notes tied at the latest start.
        old["passage"]["trip"] = "other"
        self.assertEqual(answer(self.question, self.ctx), current)
        self.assertEqual(current["passage"], before["passage"])

    def test_order_and_rebuild_source_equivalence(self):
        other = prepare(self.tables)
        expanded = deepcopy(self.tables)
        events = [(k, dict(v[0], id="extra")) for k, v in self.tables.items()]
        for table, row in events:
            expanded[table].extend([row, row.copy()])
        for ctx, order in [(self.ctx, events), (other, reversed(events))]:
            for table, row in order:
                self.assertEqual(apply_update(ctx, table, row), "accepted")
                self.assertEqual(apply_update(ctx, table, row), "duplicate")
        self.assertEqual(self.ctx, other)
        self.assertEqual(self.ctx["sources"], prepare(expanded)["sources"])

    def test_ambiguous_initial_source(self):
        row = self.tables["notes"][0]
        self.tables["notes"].append(dict(row, text="changed"))
        for _ in range(2):
            self.assertEqual(apply_update(prepare(self.tables), "notes", row), "conflict")
            self.tables["notes"].reverse()

    def test_no_private_diagnostics(self):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            apply_update(self.ctx, "notes", self.new)
            apply_update(self.ctx, "notes", dict(self.new, text="other"))
            apply_update(self.ctx, "notes", dict(self.new, start="bad"))
        self.assertEqual(stream.getvalue(), "")

    def test_batch_mode_keeps_same_answers_without_registry(self):
        batch = prepare(self.tables, track_updates=False)
        self.assertNotIn("sources", batch)
        with self.assertRaisesRegex(ValueError, "track_updates"):
            apply_update(batch, "notes", self.new)
        self.assertEqual(answer(self.question, batch), answer(self.question, self.ctx))
