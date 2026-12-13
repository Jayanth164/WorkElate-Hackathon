import unittest

from starter import answer, parse_timestamp, prepare


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.staff = {"org": "A", "staff": "employee", "active": True}
        self.alias = {
            "org": "A", "staff": "employee", "id": "original",
            "email": "user@example.test", "start": "2026-12-14T08:00+05:30",
            "end": "2026-12-14T08:30+05:30",
        }
        self.tables = {"staff": [self.staff], "aliases": [self.alias]}
        self.question = {"org": "A", "login": self.alias["email"], "at": self.alias["start"]}
        self.expected = {"staff": "employee", "alias": "original"}

    def check_answer(self, identity, **changes):
        result = answer(dict(self.question, **changes), prepare(self.tables))
        self.assertEqual(result, {"identity": identity, "passage": None,
                                  "decision": None, "note": None})

    def test_timezone_equivalence(self):
        self.assertEqual(parse_timestamp(self.alias["start"]),
                         parse_timestamp("2026-12-14T02:30Z"))

    def test_missing_offset(self):
        with self.assertRaises(ValueError):
            parse_timestamp("2026-12-14T08:00")

    def test_boundaries(self):
        self.check_answer(None, at="2026-12-14T02:29:59+00:00")
        self.check_answer(self.expected)
        self.check_answer(self.expected, at="2026-12-14T02:59:59+00:00")
        self.check_answer(None, at="2026-12-14T03:00+00:00")

    def test_transfer(self):
        self.tables["staff"].append(dict(self.staff, staff="next"))
        self.tables["aliases"].append(dict(self.alias, staff="next", id="new",
                                           start=self.alias["end"], end=None))
        self.check_answer({"staff": "next", "alias": "new"}, at=self.alias["end"])
        self.check_answer(self.expected)

    def test_uppercase_login(self):
        self.check_answer(self.expected, login=self.alias["email"].upper())

    def test_inactive_employee(self):
        self.staff["active"] = False
        self.tables["staff"].append(dict(self.staff, org="B", active=True))
        self.check_answer(None)

    def test_unknown_login(self):
        self.check_answer(None, login="unknown@example.test")

    def test_ambiguous_aliases(self):
        self.tables["aliases"].append(dict(self.alias, id="overlap"))
        self.check_answer(None)
        self.tables["staff"].append(dict(self.staff, staff="other"))
        self.tables["aliases"][-1]["staff"] = "other"
        self.check_answer(None)

    def test_other_organisation(self):
        self.tables["staff"].append(dict(self.staff, org="B"))
        self.tables["aliases"].append(dict(self.alias, org="B", id="foreign"))
        self.check_answer(self.expected)

    def test_replayed_alias(self):
        self.tables["aliases"].append(self.alias.copy())
        self.check_answer(self.expected)
