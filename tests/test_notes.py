import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from starter import answer, prepare

DAY = "2026-12-14"
EARLY = DAY + "T08:00+05:30"
START = DAY + "T08:41+05:30"
NOW = DAY + "T08:53+05:30"
END = DAY + "T08:54+05:30"
LATER = DAY + "T09:00+05:30"


class NoteTests(unittest.TestCase):
    def setUp(self):
        login = "rider@example.test"
        self.question = dict(org="A", login=login, at=NOW)
        self.note = dict(org="A", owner="one", id="n", text="  Synthetic ✓\n",
                         start=START, forgot=END)
        self.expected = dict(source="n", text=self.note["text"])
        self.tables = dict(
            staff=[dict(org="A", staff="one", active=True)],
            aliases=[dict(org="A", staff="one", id="alias", email=login,
                          start=EARLY, end=None)],
            mail=[dict(org="A", id="mail", sender="tickets@tamarind.example",
                       to=login, sent=EARLY, received=EARLY,
                       body=f"Pass 1 | Board bus | {DAY}")],
            dispatch=[dict(org="A", trip="bus", day=DAY, id="sheet", route="R1",
                           kind="sheet", status="approved", revision=1, at=EARLY,
                           access_ends=None, gate=4)],
            notes=[self.note],
        )

    def result(self, at=NOW):
        return answer(dict(self.question, at=at), prepare(self.tables))

    def test_exact_schema_and_text_with_unconfirmed_gate(self):
        result = self.result()
        self.assertIsNone(result["decision"]["gate"])
        self.assertEqual(result["note"], self.expected)

    def test_no_notes(self):
        self.tables["notes"].clear()
        self.assertIsNone(self.result()["note"])

    def test_other_employee(self):
        self.note["owner"] = "two"
        self.assertIsNone(self.result()["note"])

    def test_other_organisation(self):
        self.note["org"] = "B"
        self.assertIsNone(self.result()["note"])

    def test_future(self):
        self.assertIsNone(self.result(EARLY)["note"])

    def test_inclusive_start(self):
        self.assertEqual(self.result(START)["note"], self.expected)

    def test_exclusive_forgot(self):
        self.assertIsNone(self.result(END)["note"])

    def test_missing_forgot(self):
        del self.note["forgot"]
        self.assertEqual(self.result(LATER)["note"], self.expected)

    def test_null_forgot(self):
        self.note["forgot"] = None
        self.assertEqual(self.result(LATER)["note"], self.expected)

    def test_latest_eligible_in_any_order(self):
        self.tables["notes"].extend([
            dict(self.note, id="future", start=LATER, forgot=None),
            dict(self.note, id="older", start=EARLY),
            dict(self.note, id="middle", start=DAY + "T08:30+05:30"),
        ])
        self.assertEqual(self.result()["note"], self.expected)
        self.tables["notes"].reverse()
        self.assertEqual(self.result()["note"], self.expected)

    def test_older_still_eligible_after_newer_forgotten(self):
        self.tables["notes"].append(dict(self.note, id="old", text="Earlier",
                                         start=EARLY, forgot=None))
        self.assertEqual(self.result(END)["note"], dict(source="old", text="Earlier"))

    def test_timezone_equivalence(self):
        self.assertEqual(self.result(DAY + "T03:11Z")["note"], self.expected)
        self.assertIsNone(self.result(DAY + "T03:24Z")["note"])

    def test_invalid_identity(self):
        self.question["login"] = "unknown@example.test"
        self.assertTrue(all(value is None for value in self.result().values()))

    def test_missing_passage(self):
        self.tables["mail"].clear()
        self.assertIsNone(self.result()["note"])

    def test_winning_cancellation(self):
        self.tables["mail"].append(dict(self.tables["mail"][0], id="cancel",
                                        body=f"Pass 2 | Cancel | {DAY}"))
        result = self.result()
        self.assertEqual(result["passage"]["mail"], "cancel")
        self.assertIsNone(result["note"])

    def test_reused_context_across_revocation(self):
        context = prepare(self.tables)
        for at, expected in [(NOW, self.expected), (END, None), (LATER, None),
                             (START, self.expected), (END, None)]:
            self.assertEqual(answer(dict(self.question, at=at), context)["note"], expected)

    def test_no_diagnostics_or_content_after_revocation(self):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = self.result(LATER)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn("Synthetic", json.dumps(result))

    def test_note_does_not_change_other_groups(self):
        before = self.result()
        self.note["text"] = "Gate 99"
        after = self.result()
        for group in ("identity", "passage", "decision"):
            self.assertEqual(before[group], after[group])

    def test_replay_and_distinct_tied_notes(self):
        self.tables["notes"].append(self.note.copy())
        self.assertEqual(self.result()["note"], self.expected)
        self.tables["notes"].append(dict(self.note, id="another"))
        self.assertIsNone(self.result()["note"])

    def test_stale_copy_cannot_restore_revoked_source(self):
        self.tables["notes"].append(dict(self.note, forgot=None))
        for _ in range(2):
            self.assertEqual(self.result()["note"], self.expected)
            self.assertIsNone(self.result(END)["note"])
            self.tables["notes"].reverse()

    def test_conflicting_source_text_is_withheld(self):
        self.tables["notes"].append(dict(self.note, text="Different"))
        self.assertIsNone(self.result()["note"])
