import unittest

from starter import answer, prepare


DAY = "2026-12-14"
START = DAY + "T08:00+05:30"
NOW = DAY + "T08:53+05:30"


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.sheet = dict(org="A", trip="bus", day=DAY, route="R1", gate=4,
                          id="s", kind="sheet", status="approved", revision=3,
                          at=START, access_ends=None)
        self.marshal = dict(self.sheet, id="m", kind="marshal", status="confirmed",
                            revision=1, route="other")
        self.records = [self.sheet, self.marshal]
        login = "rider@example.test"
        self.question = dict(org="A", login=login, at=NOW)
        self.tables = dict(
            staff=[dict(org="A", staff="rider", active=True)],
            aliases=[dict(org="A", staff="rider", id="alias", email=login,
                          start=START, end=None)],
            mail=[dict(org="A", sender="tickets@tamarind.example", to=login,
                       id="ticket", sent=START, received=START,
                       body=f"Pass 1 | Board bus | {DAY}")],
            dispatch=self.records,
        )
        self.expected = dict(route="R1", gate=4, sheet="s", marshal="m")
        self.proof = dict(mail="ticket", alias="alias", trip="bus")

    def check_decision(self, expected):
        result = answer(self.question, prepare(self.tables))
        self.assertEqual(result["passage"], self.proof)
        self.assertEqual(result["decision"], expected)
        self.assertIsNone(result["note"])

    def test_matching_gates_and_sheet_route(self):
        self.check_decision(self.expected)

    def test_disagreement_keeps_both_sources(self):
        self.marshal["gate"] = 7
        self.check_decision(dict(self.expected, gate=None))

    def test_missing_sheet(self):
        self.records.remove(self.sheet)
        self.check_decision(None)

    def test_missing_marshal(self):
        self.records.remove(self.marshal)
        self.check_decision(dict(self.expected, gate=None, marshal=None))

    def test_draft_sheet(self):
        self.sheet["status"] = "draft"
        self.check_decision(None)

    def test_unconfirmed_marshal(self):
        self.marshal["status"] = "pending"
        self.check_decision(dict(self.expected, gate=None, marshal=None))

    def test_revision_beats_later_post(self):
        self.sheet["at"] = NOW
        self.records.append(dict(self.sheet, id="higher", at=START, revision=10))
        self.check_decision(dict(self.expected, sheet="higher"))

    def test_later_post_breaks_revision_tie(self):
        self.records.insert(0, dict(self.sheet, id="latest", at=DAY + "T03:22Z"))
        self.check_decision(dict(self.expected, sheet="latest"))

    def test_future_revision(self):
        self.records.append(dict(self.sheet, id="future", at=DAY + "T03:23:01Z", revision=9))
        self.check_decision(self.expected)

    def test_expired_revision(self):
        self.records.append(dict(self.marshal, id="expired", revision=9,
                                 access_ends=DAY + "T03:23Z"))
        self.check_decision(self.expected)

    def test_zero_length_interval(self):
        self.sheet.update(at=NOW, access_ends=NOW)
        self.check_decision(None)

    def test_organisation(self):
        self.marshal["org"] = "B"
        self.check_decision(dict(self.expected, gate=None, marshal=None))

    def test_trip(self):
        self.sheet["trip"] = "another"
        self.check_decision(None)

    def test_service_day(self):
        self.sheet["day"] = "2026-12-13"
        self.check_decision(None)

    def test_visibility_at_question_time(self):
        self.marshal["at"] = DAY + "T03:23Z"
        context = prepare(self.tables)
        self.assertEqual(answer(self.question, context)["decision"], self.expected)
        earlier = dict(self.question, at=DAY + "T08:52+05:30")
        self.assertEqual(answer(earlier, context)["decision"],
                         dict(self.expected, gate=None, marshal=None))

    def test_newer_conflicting_marshal_beats_older_agreement(self):
        self.records.append(dict(self.marshal, id="new", revision=2, gate=7))
        self.check_decision(dict(self.expected, marshal="new", gate=None))

    def test_replay_and_unresolved_tie(self):
        self.records.append(self.marshal.copy())
        self.check_decision(self.expected)
        self.records.append(dict(self.marshal, id="conflict", gate=7))
        self.check_decision(dict(self.expected, marshal=None, gate=None))
        self.records.reverse()
        self.check_decision(dict(self.expected, marshal=None, gate=None))

    def test_invalid_identity(self):
        self.question["login"] = "unknown@example.test"
        self.assertEqual(answer(self.question, prepare(self.tables)),
                         dict(identity=None, passage=None, decision=None, note=None))

    def test_no_passage(self):
        self.tables["mail"].clear()
        self.proof = None
        self.check_decision(None)

    def test_cancellation(self):
        self.tables["mail"].append(dict(self.tables["mail"][0], id="cancel",
                                        body=f"Pass 2 | Cancel | {DAY}"))
        self.proof = dict(self.proof, mail="cancel", trip=None)
        self.check_decision(None)
