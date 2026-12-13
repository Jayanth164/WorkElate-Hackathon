"""Replay original pilot events in memory. Never log personal note data."""
import unittest
from pathlib import Path

from starter import (SERVICE_DAY, TABLES, answer, apply_update, parse_ticket,
                     parse_timestamp, prepare, read, resolve_alias)


def instant(clock):
    return parse_timestamp(f"{SERVICE_DAY}T{clock}+05:30")


class PilotReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(__file__).resolve().parents[1] / "data/1000/shuttle"
        cls.tables = {name: list(read(folder, name)) for name in TABLES}
        cls.questions = {q["id"]: q for q in read(folder, "questions")}
        cls.mail = {m["id"]: m for m in cls.tables["mail"]}

    def start(self, withheld, *, isolated=False):
        self.snapshot = dict(self.tables, mail=[] if isolated else [
            m for m in self.tables["mail"] if m["id"] not in withheld])
        self.ctx = prepare(self.snapshot)

    def insert(self, mid):
        event = self.mail[mid]
        self.assertEqual(apply_update(self.ctx, "mail", event), "accepted")
        self.snapshot["mail"].append(event)

    def check(self, qid, staff):
        q = self.questions[qid]
        self.assertEqual(parse_timestamp(q["at"]), instant("09:00"))
        live = answer(q, self.ctx)
        fresh = answer(q, prepare(self.snapshot, track_updates=False))
        self.assertTrue(live == fresh, f"Rebuild mismatch for {qid}")
        self.assertEqual(live["identity"]["staff"], staff)
        return live

    def test_cancellation_replay_and_delayed_boarding(self):
        cancel, future = "x52965df424b7", "x4911570b38bf"
        self.start({cancel, future})
        rider = ("xb9e1dab8fe5c", "U00725")
        before = self.check(*rider)
        self.assertEqual(before["passage"], dict(mail="x67145ba08f58",
                         alias="xa0b183c17b6f", trip="trip49703b4bc7c5"))
        self.assertEqual(before["decision"]["gate"], 10)
        for mid, number in ((before["passage"]["mail"], 8), (cancel, 10), (future, 19)):
            self.assertEqual(parse_ticket(self.mail[mid]["body"], SERVICE_DAY)[0], number)
        self.insert(cancel)
        stopped = self.check(*rider)
        self.assertEqual(stopped["passage"], dict(mail=cancel, alias="x8e4aa0e3884e", trip=None))
        self.assertIsNone(stopped["decision"])
        self.assertTrue(stopped["note"] is None)
        bucket = self.ctx["tickets"]["TW", rider[1]]
        size = len(bucket)
        self.assertEqual(apply_update(self.ctx, "mail", self.mail[cancel]), "duplicate")
        self.assertEqual(len(self.ctx["tickets"]["TW", rider[1]]), size)
        self.assertTrue(self.check(*rider) == stopped)
        self.assertEqual(parse_timestamp(self.mail[future]["received"]), instant("09:04"))
        self.insert(future)
        self.assertTrue(self.check(*rider) == stopped)
        self.assertEqual(before["decision"]["gate"], 10)

    def test_transfer_during_transit(self):
        mid = "x16ba2c7289cd"
        self.start({mid})
        row = self.mail[mid]
        self.assertEqual(parse_timestamp(row["sent"]), instant("07:11"))
        self.assertEqual(parse_timestamp(row["received"]), instant("08:58"))
        for clock, staff, alias in (("07:11", "U00192", "x1e6047f5240a"),
                                    ("08:29:59", "U00192", "x1e6047f5240a"),
                                    ("08:30", "U00193", "x02fb4fe49b2c")):
            self.assertEqual(resolve_alias("TW", row["to"], instant(clock), self.ctx),
                             dict(staff=staff, alias=alias))
        self.insert(mid)
        matches = [(key, available, rank, proof) for key, bucket in self.ctx["tickets"].items()
                   for available, rank, proof in bucket if proof["mail"] == mid]
        self.assertEqual(matches, [(("TW", "U00192"), instant("08:58"), (4, instant("07:11")),
                                    dict(mail=mid, alias="x1e6047f5240a", trip="trip49703b4bc7c5"))])
        old = self.check("x2450ead0cad4", "U00192")
        self.assertEqual(old["passage"]["mail"], "x8cc1ffc0a221")
        self.check("xc3a9538f130f", "U00193")

    def test_equal_pass_both_orders(self):
        early, late = "x18ffa9447822", "x1d58565ac25e"
        for mid, clock in ((early, "08:04"), (late, "08:53")):
            self.assertEqual(parse_ticket(self.mail[mid]["body"], SERVICE_DAY),
                             (5, "trip09b366dee158"))
            self.assertEqual(parse_timestamp(self.mail[mid]["sent"]), instant(clock))
        results = []
        for first, second in ((early, late), (late, early)):
            self.start((), isolated=True)
            self.insert(first)
            rider = ("x58d0c7e1e480", "U00287")
            self.assertEqual(self.check(*rider)["passage"]["mail"], first)
            self.insert(second)
            result = self.check(*rider)
            self.assertEqual(result["passage"]["mail"], late)
            results.append(result)
        self.assertTrue(results[0] == results[1])
