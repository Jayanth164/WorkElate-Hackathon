import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy

from starter import answer, apply_update, prepare, revoke_note

DAY = "2026-12-14"
EARLY = DAY + "T08:00+05:30"
START = DAY + "T08:41+05:30"
BEFORE = DAY + "T08:53+05:30"
END = DAY + "T08:54+05:30"
AFTER = DAY + "T09:00+05:30"


class LiveNoteTests(unittest.TestCase):
    def setUp(self):
        self.q = dict(id="q", org="A", login="one@example.test", at=END)
        self.tables = dict(staff=[], aliases=[], mail=[], dispatch=[], notes=[])
        for org, owner in (("A", "one"), ("A", "two"), ("B", "one")):
            login = owner + "@example.test"
            self.tables["staff"].append(dict(org=org, staff=owner, id=owner, active=True))
            self.tables["aliases"].append(dict(org=org, staff=owner, id=owner, email=login,
                                               start=EARLY, end=None))
            self.tables["mail"].append(dict(org=org, id=owner, to=login, sent=EARLY,
                                            received=EARLY, sender="tickets@tamarind.example",
                                            body=f"Pass 1 | Board bus | {DAY}"))
        self.tables["dispatch"].append(dict(org="A", trip="bus", day=DAY, id="s",
            kind="sheet", status="approved", gate=4, route="R1", revision=1,
            at=EARLY, access_ends=None))
        self.ctx = prepare(self.tables)
        self.row = dict(org="A", owner="one", id="n", text="  PRIVATE synthetic ✓\n",
                        start=START, forgot=None)
        self.expected = dict(source="n", text=self.row["text"])

    def insert(self, **changes):
        row = dict(self.row, **changes)
        self.assertEqual(apply_update(self.ctx, "notes", row), "accepted")
        self.tables["notes"].append(row.copy())
        self.assertFalse(self.ctx["pending"])

    def revoke(self, cutoff=END):
        return revoke_note(self.ctx, "A", "one", "n", cutoff)

    def compare(self, at=END, **changes):
        q = dict(self.q, at=at, **changes)
        live = answer(q, self.ctx)
        rebuilt = answer(q, prepare(self.tables, track_updates=False))
        self.assertEqual(live, rebuilt)
        return live["note"]

    def test_insert(self):
        self.assertIsNone(self.compare())
        self.insert()
        self.assertEqual(self.compare(), self.expected)

    def test_latest_and_fallback(self):
        self.insert(id="old", start=EARLY, text="older")
        self.insert(forgot=END)
        self.assertEqual(self.compare(BEFORE), self.expected)
        self.assertEqual(self.compare(), dict(source="old", text="older"))

    def test_future(self):
        self.insert(start=AFTER)
        self.assertIsNone(self.compare())

    def test_inclusive_start(self):
        self.insert()
        self.assertEqual(self.compare(START), self.expected)

    def test_exclusive_forgot(self):
        self.insert(forgot=END)
        self.assertIsNone(self.compare())

    def test_open_ended(self):
        self.insert()
        self.assertEqual(self.compare(AFTER), self.expected)

    def test_wrong_owner(self):
        self.insert(owner="two")
        self.assertIsNone(self.compare())

    def test_wrong_org(self):
        self.insert(org="B")
        self.assertIsNone(self.compare())

    def test_missing_identity(self):
        self.insert()
        self.assertIsNone(self.compare(login="unknown@example.test"))

    def test_no_boarding(self):
        self.tables["mail"].clear()
        self.ctx = prepare(self.tables)
        self.insert()
        self.assertIsNone(self.compare())

    def test_cancelled(self):
        self.tables["mail"][0]["body"] = f"Pass 2 | Cancel | {DAY}"
        self.ctx = prepare(self.tables)
        self.insert()
        self.assertIsNone(self.compare())

    def test_unconfirmed_gate(self):
        self.insert()
        self.assertIsNone(answer(self.q, self.ctx)["decision"]["gate"])
        self.assertEqual(self.compare(), self.expected)

    def test_duplicate(self):
        self.insert()
        self.assertEqual(apply_update(self.ctx, "notes", self.row), "duplicate")
        self.assertEqual(len(self.ctx["notes"]["A", "one"]), 1)
        self.assertEqual(self.compare(), self.expected)

    def test_changed_forgot_is_conflict(self):
        self.insert()
        self.assertEqual(apply_update(self.ctx, "notes", dict(self.row, forgot=END)), "conflict")
        self.assertEqual(self.compare(), self.expected)

    def test_revocation_boundaries_and_rebuild(self):
        self.insert()
        self.assertEqual(self.revoke(DAY + "T03:24Z"), "accepted")
        self.tables["notes"][0]["forgot"] = END
        for at, expected in [(BEFORE, self.expected), (END, None), (AFTER, None),
                             (START, self.expected), (END, None)]:
            with self.subTest(at=at):
                self.assertEqual(self.compare(at), expected)

    def test_stale_and_conflicting_replays(self):
        self.insert()
        self.revoke()
        self.tables["notes"][0]["forgot"] = END
        for row, status in [(self.row, "duplicate"), (dict(self.row, forgot=AFTER), "conflict"),
                            (dict(self.row, text="changed"), "conflict")]:
            self.assertEqual(apply_update(self.ctx, "notes", row), status)
            self.assertIsNone(self.compare())

    def test_snapshot_and_old_answer_isolation(self):
        self.tables["notes"].append(self.row)
        self.ctx = prepare(self.tables)
        old = answer(self.q, self.ctx)
        saved = deepcopy(old)
        self.revoke()
        self.assertEqual(old, saved)
        self.assertEqual(old["note"], self.expected)
        self.assertEqual(answer(self.q, self.ctx), dict(saved, note=None))

    def test_unrelated_riders(self):
        self.insert()
        self.insert(owner="two", id="another")
        self.insert(org="B")
        self.revoke()
        self.tables["notes"][0]["forgot"] = END
        self.assertIsNone(self.compare())
        self.assertEqual(self.compare(org="B"), self.expected)
        self.assertEqual(self.compare(login="two@example.test")["source"], "another")

    def test_no_private_diagnostics(self):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            statuses = [apply_update(self.ctx, "notes", self.row), self.revoke(),
                        apply_update(self.ctx, "notes", self.row),
                        apply_update(self.ctx, "notes", dict(self.row, text="changed"))]
            result = answer(self.q, self.ctx)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn("PRIVATE", json.dumps([statuses, result, self.ctx["update_metrics"]]))

    def test_revocation_before_insert(self):
        self.revoke()
        self.insert()
        self.tables["notes"][0]["forgot"] = END
        self.assertIsNone(self.compare())
        self.assertEqual(self.compare(BEFORE), self.expected)

    def test_earliest_cutoff_wins(self):
        self.insert()
        self.assertEqual(self.revoke(AFTER), "accepted")
        self.assertEqual(self.revoke(), "accepted")
        self.assertEqual(self.revoke(), "duplicate")
        self.assertEqual(self.revoke(AFTER), "unchanged")
        self.tables["notes"][0]["forgot"] = END
        self.assertIsNone(self.compare())

    def test_source_cutoff_cannot_be_extended(self):
        self.insert(forgot=END)
        self.revoke(AFTER)
        self.assertIsNone(self.compare())

    def test_invalid_revocation_is_atomic(self):
        self.insert()
        before = deepcopy(self.ctx)
        for value in (None, "", "2026-12-14T08:54", "bad"):
            self.assertEqual(self.revoke(value), "invalid")
        self.assertEqual(revoke_note(self.ctx, "A", "", "n", END), "invalid")
        self.assertEqual(before, self.ctx)

    def test_revoking_latest_reveals_only_eligible_older_source(self):
        self.insert(id="old", start=EARLY, text="older")
        self.insert()
        self.revoke()
        self.tables["notes"][1]["forgot"] = END
        self.assertEqual(self.compare(), dict(source="old", text="older"))
