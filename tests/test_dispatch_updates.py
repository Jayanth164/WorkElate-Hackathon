import unittest
from copy import deepcopy

from starter import answer, apply_update, prepare


DAY = "2026-12-14"
NOW = DAY + "T08:53+05:30"
EARLY = DAY + "T08:00+05:30"
LATER = DAY + "T08:54+05:30"


class DispatchUpdateTests(unittest.TestCase):
    def setUp(self):
        login = "rider@example.test"
        self.q = dict(id="question", org="A", login=login, at=NOW)
        self.tables = dict(
            staff=[dict(id="staff", org="A", staff="one", active=True)],
            aliases=[dict(id="alias", org="A", staff="one", email=login,
                          start=EARLY, end=None)],
            mail=[dict(id="mail", org="A", sender="tickets@tamarind.example",
                       to=login, sent=EARLY, received=EARLY,
                       body=f"Pass 1 | Board bus | {DAY}")],
            dispatch=[],
        )
        self.sheet = dict(id="s", org="A", trip="bus", day=DAY, kind="sheet",
                          status="approved", revision=3, at=EARLY, access_ends=None,
                          route="R1", gate=7)
        self.marshal = dict(self.sheet, id="m", kind="marshal", status="confirmed",
                            revision=2, at=DAY + "T03:23Z")
        self.waiting = dict(route="R1", gate=None, sheet="s", marshal=None)
        self.confirmed = dict(self.waiting, gate=7, marshal="m")
        self.ctx = prepare(self.tables)

    def compare(self, at=NOW):
        question = dict(self.q, at=at)
        live = answer(question, self.ctx)
        rebuilt = answer(question, prepare(self.tables, track_updates=False))
        self.assertEqual(live, rebuilt)
        return live["decision"]

    def insert(self, row):
        self.assertEqual(apply_update(self.ctx, "dispatch", row), "accepted")
        self.assertFalse(self.ctx["pending"])
        self.tables["dispatch"].append(row.copy())
        return self.compare()

    def test_sheet_alone(self):
        self.assertIsNone(self.compare())
        self.assertEqual(self.insert(self.sheet), self.waiting)

    def test_same_question_before_and_after_confirmation(self):
        self.tables["dispatch"].append(self.sheet)
        self.ctx = prepare(self.tables)
        old = answer(self.q, self.ctx)
        saved = deepcopy(old)
        self.assertEqual(old["decision"], self.waiting)
        self.assertEqual(self.insert(self.marshal), self.confirmed)
        self.assertEqual(old, saved)
        self.assertEqual(self.ctx["update_metrics"]["dispatch"]["candidates"], 2)

    def test_marshal_first(self):
        self.assertIsNone(self.insert(self.marshal))
        self.assertEqual(self.insert(self.sheet), self.confirmed)

    def test_newer_conflicting_marshal(self):
        self.insert(self.sheet)
        self.insert(self.marshal)
        conflict = dict(self.marshal, id="other", revision=4, gate=5)
        self.assertEqual(self.insert(conflict), dict(self.confirmed, gate=None, marshal="other"))

    def test_higher_sheet_revision(self):
        self.insert(self.sheet)
        self.insert(self.marshal)
        change = dict(self.sheet, id="new", revision=4, gate=5, route="R2")
        self.assertEqual(self.insert(change), dict(self.confirmed, sheet="new", gate=None, route="R2"))

    def test_lower_revision_posted_later(self):
        self.insert(self.sheet)
        lower = dict(self.sheet, id="old", revision=1, at=NOW)
        self.assertEqual(self.insert(lower), self.waiting)

    def test_later_post_breaks_tie(self):
        self.insert(self.sheet)
        later = dict(self.sheet, id="later", at=NOW)
        self.assertEqual(self.insert(later), dict(self.waiting, sheet="later"))

    def test_future_then_inclusive_posting(self):
        self.insert(self.sheet)
        self.assertEqual(self.insert(dict(self.marshal, at=LATER)), self.waiting)
        self.assertEqual(self.compare(LATER), self.confirmed)
        self.assertEqual(self.compare(), self.waiting)

    def test_expiration_at_question(self):
        self.insert(self.sheet)
        expired = dict(self.marshal, at=EARLY, access_ends=NOW)
        self.assertEqual(self.insert(expired), self.waiting)
        self.assertEqual(self.compare(EARLY), self.confirmed)

    def test_bucket_isolation(self):
        self.insert(self.sheet)
        for field, value in (("org", "B"), ("trip", "different"), ("day", "2026-12-13")):
            with self.subTest(field=field):
                unrelated = dict(self.marshal, id=field, **{field: value})
                self.assertEqual(self.insert(unrelated), self.waiting)
        self.assertEqual(len(self.ctx["dispatch"]), 4)

    def test_draft_sheet(self):
        self.assertIsNone(self.insert(dict(self.sheet, status="draft")))
        self.assertFalse(self.ctx["dispatch"])

    def test_unconfirmed_marshal(self):
        self.insert(self.sheet)
        self.assertEqual(self.insert(dict(self.marshal, status="pending")), self.waiting)

    def test_100_replays(self):
        self.insert(self.sheet)
        before = deepcopy(self.ctx["dispatch"])
        for _ in range(100):
            self.assertEqual(apply_update(self.ctx, "dispatch", self.sheet), "duplicate")
        self.assertEqual(self.ctx["dispatch"], before)
        self.assertEqual(self.ctx["update_metrics"]["dispatch"],
                         dict(accepted=1, duplicate=100, rejected=0, candidates=1))
        self.assertEqual(self.compare(), self.waiting)

    def test_rejections_preserve_source_and_index(self):
        self.insert(self.sheet)
        before = deepcopy(self.ctx)
        for event, status in [(dict(self.sheet, gate=9), "conflict"),
                              (dict(self.marshal, access_ends="bad"), "invalid"),
                              (dict(self.marshal, revision=True), "invalid")]:
            self.assertEqual(apply_update(self.ctx, "dispatch", event), status)
        for key in before.keys() - {"update_metrics"}:
            self.assertEqual(self.ctx[key], before[key])
        metrics = self.ctx["update_metrics"]
        self.assertEqual(metrics["rejected"], 3)
        self.assertEqual(metrics["dispatch"]["rejected"], 3)
        self.assertEqual(self.compare(), self.waiting)

    def test_distinct_ids_at_same_rank(self):
        self.insert(self.sheet)
        self.insert(self.marshal)
        self.assertEqual(self.insert(dict(self.marshal, id="second")), self.waiting)
        self.assertEqual(len(self.ctx["dispatch"]["A", "bus", DAY, "marshal"]), 2)

    def test_input_detached(self):
        self.insert(self.sheet)
        self.insert(self.marshal)
        self.marshal["gate"] = 9
        self.assertEqual(self.compare(), self.confirmed)

    def test_independent_order(self):
        events = [self.sheet, self.marshal, dict(self.sheet, id="old", revision=1, gate=9)]
        for sequence in (events, reversed(events)):
            self.tables["dispatch"] = []
            self.ctx = prepare(self.tables)
            for row in sequence:
                self.insert(row)
            self.assertEqual(self.compare(), self.confirmed)
