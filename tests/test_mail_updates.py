import unittest
from copy import deepcopy
from unittest.mock import patch

from starter import answer, apply_update, prepare, revoke_note

DAY = "2026-12-14"
START, SENT, TRANSFER, NOW, LATER = [
    DAY + "T" + time + "+05:30" for time in ("07:00", "08:00", "08:30", "09:00", "09:04")
]


class MailUpdateTests(unittest.TestCase):
    def setUp(self):
        self.q = dict(org="A", login="one@example.test", at=NOW)
        staff = [dict(org="A", id=s, staff=s, active=s != "inactive")
                 for s in ("one", "two", "inactive")]
        aliases = [dict(org="A", id=s, staff=s, email=s + "@example.test",
                        start=START, end=None) for s in ("one", "two", "inactive")]
        self.address = "badge@example.test"
        aliases.extend([dict(aliases[0], id="old", email=self.address, end=TRANSFER),
                        dict(aliases[1], id="new", email=self.address, start=TRANSFER)])
        sheet = dict(org="A", id="s", day=DAY, trip="bus", route="R1", kind="sheet",
                     status="approved", revision=1, gate=4, at=START, access_ends=None)
        self.tables = dict(staff=staff, aliases=aliases, mail=[],
                           dispatch=[sheet, dict(sheet, id="m", kind="marshal", status="confirmed"),
                                     dict(sheet, id="s2", trip="other", route="R2", gate=7)],
                           notes=[dict(org="A", id="n", owner="one", start=START,
                                       text="synthetic", forgot=None)])
        self.ctx = prepare(self.tables)

    def mail(self, number=9, trip="bus", **changes):
        action = "Cancel" if trip is None else "Board " + trip
        row = dict(id=str(number), org="A", sender="tickets@tamarind.example",
                   to=self.address.upper(), sent=SENT, received=NOW,
                   body=f"Pass {number} | {action} | {DAY}\nPRIVATE_BODY")
        return dict(row, **changes)

    def compare(self, **changes):
        q = dict(self.q, **changes)
        live = answer(q, self.ctx)
        fresh = prepare(self.tables, track_updates=False)
        self.assertNotIn("tickets_by_recipient", fresh)
        self.assertEqual(live, answer(q, fresh))
        return live

    def insert(self, row):
        self.assertEqual(apply_update(self.ctx, "mail", row), "accepted")
        self.tables["mail"].append(row.copy())
        self.assertFalse(self.ctx["pending"])
        return self.compare()

    def test_transfer_in_transit_and_inclusive_receipt(self):
        self.assertIsNone(self.compare()["passage"])
        result = self.insert(self.mail())
        self.assertEqual(result["passage"], dict(mail="9", alias="old", trip="bus"))
        self.assertEqual(result["decision"]["gate"], 4)
        self.assertEqual(result["note"]["source"], "n")
        self.assertIsNone(self.compare(login="two@example.test")["passage"])

    def test_transfer_boundary_and_after(self):
        for n, at in enumerate((DAY + "T03:00Z", NOW), 1):
            self.assertIsNone(self.insert(self.mail(n, sent=at))["passage"])
            self.assertEqual(self.compare(login="two@example.test")["passage"],
                             dict(mail=str(n), alias="new", trip="bus"))

    def test_higher_pass_changes_trip_without_confirmation(self):
        self.insert(self.mail())
        result = self.insert(self.mail(10, "other"))
        self.assertEqual(result["passage"]["trip"], "other")
        self.assertEqual(result["decision"], dict(route="R2", gate=None, sheet="s2", marshal=None))
        self.assertIsNotNone(result["note"])

    def test_lower_board_and_cancel_lose(self):
        prior = self.insert(self.mail())
        self.assertEqual(self.insert(self.mail(8, "other")), prior)
        self.assertEqual(self.insert(self.mail(7, None)), prior)

    def test_filtered_sources(self):
        for i, changes in enumerate((
            dict(sender="tickets@tamarind-ops.example"), dict(body="Pass -4 | Cancel | " + DAY),
            dict(body="Forwarded\n" + self.mail()["body"]),
            dict(body="Pass 2 | Cancel | 2026-12-13"),
            dict(body="Pass " + "9"*10000 + " | Cancel | " + DAY),
        )):
            with self.subTest(i=i):
                event = self.mail(id=str(i), **changes)
                self.assertIsNone(self.insert(event)["passage"])
                self.assertEqual(apply_update(self.ctx, "mail", event), "duplicate")
        self.assertFalse(self.ctx["tickets_by_recipient"])
        counts = self.ctx["update_metrics"]["mail"]
        self.assertEqual((counts["filtered_sender"], counts["filtered_ticket"]), (1, 4))

    def test_invalid_record_is_atomic(self):
        before = deepcopy(self.ctx)
        for changes in (dict(sent="invalid"), dict(received="2026-12-14T08:15"),
                        dict(body=None), dict(to="")):
            self.assertEqual(apply_update(self.ctx, "mail", self.mail(**changes)), "invalid")
        for key in before.keys() - {"update_metrics"}:
            self.assertEqual(self.ctx[key], before[key])
        self.assertEqual(self.ctx["update_metrics"]["mail"]["invalid"], 4)
        self.insert(self.mail())

    def test_unassigned_ownership(self):
        self.tables["aliases"].append(dict(self.tables["aliases"][-2], id="overlap"))
        self.ctx = prepare(self.tables)
        for i, changes in enumerate(({}, dict(org="B"), dict(to="missing@example.test"),
                                     dict(to="inactive@example.test"))):
            event = self.mail(id=str(i), **changes)
            self.assertIsNone(self.insert(event)["passage"])
            bucket = (event["org"], event["to"].casefold())
            meta, = self.ctx["tickets_by_recipient"][bucket]
            self.assertEqual((meta.mail, meta.staff, meta.alias), (str(i), None, None))
        self.assertFalse(self.ctx["tickets"])
        self.assertEqual(self.ctx["update_metrics"]["mail"]["unresolved"], 4)
        self.assertEqual(self.ctx["tickets_by_recipient"], prepare(self.tables)["tickets_by_recipient"])

    def test_wrong_org_with_valid_owner(self):
        self.tables["staff"].append(dict(self.tables["staff"][0], org="B"))
        self.tables["aliases"].append(dict(self.tables["aliases"][0], org="B"))
        self.ctx = prepare(self.tables)
        self.assertIsNone(self.insert(self.mail(org="B", to=self.q["login"]))["passage"])
        self.assertEqual(self.compare(org="B")["passage"]["mail"], "9")

    def test_future_receipt(self):
        self.assertIsNone(self.insert(self.mail(received=LATER))["passage"])
        self.assertEqual(self.compare(at=LATER)["passage"]["mail"], "9")
        self.assertIsNone(self.compare()["passage"])

    def test_future_sent(self):
        self.assertIsNone(self.insert(self.mail(sent=LATER, to=self.q["login"]))["passage"])
        self.assertIsNotNone(self.compare(at=LATER)["passage"])

    def test_delayed_older_mail_loses_equal_pass(self):
        prior = self.insert(self.mail(sent=TRANSFER, received=TRANSFER, to=self.q["login"]))
        self.assertEqual(self.insert(self.mail(id="older")), prior)
        self.assertEqual(prior["passage"]["mail"], "9")

    def test_distinct_ids_tied(self):
        self.insert(self.mail())
        self.assertIsNone(self.insert(self.mail(id="tie"))["passage"])
        self.assertEqual(len(self.ctx["tickets"]["A", "one"]), 2)

    def test_cancellation_and_reboarding_after_revocation(self):
        self.insert(self.mail())
        result = self.insert(self.mail(10, None))
        self.assertEqual(result["passage"], dict(mail="10", alias="old", trip=None))
        self.assertIsNone(result["decision"])
        self.assertIsNone(result["note"])
        self.assertEqual(revoke_note(self.ctx, "A", "one", "n", NOW), "accepted")
        self.tables["notes"][0]["forgot"] = NOW
        restored = self.insert(self.mail(11))
        self.assertEqual(restored["decision"]["gate"], 4)
        self.assertIsNone(restored["note"])

    def test_equal_later_cancel(self):
        self.insert(self.mail())
        result = self.insert(self.mail(9, None, id="stop", sent=NOW, to=self.q["login"]))
        self.assertEqual(result["passage"], dict(mail="stop", alias="one", trip=None))

    def test_future_cancel(self):
        prior = self.insert(self.mail())
        self.assertEqual(self.insert(self.mail(10, None, received=LATER)), prior)
        self.assertIsNone(self.compare(at=LATER)["passage"]["trip"])

    def test_replays_and_conflict(self):
        event = self.mail()
        prior = self.insert(event)
        before = deepcopy(self.ctx)
        for _ in range(100):
            self.assertEqual(apply_update(self.ctx, "mail", event), "duplicate")
        self.assertEqual(apply_update(self.ctx, "mail", self.mail(9, None)), "conflict")
        for key in before.keys() - {"update_metrics"}:
            self.assertEqual(self.ctx[key], before[key])
        self.assertEqual(self.compare(), prior)
        counts = self.ctx["update_metrics"]["mail"]
        self.assertEqual((counts["accepted"], counts["duplicate"], counts["conflict"]), (1, 100, 1))

    def test_snapshot_replay(self):
        event = self.mail()
        self.tables["mail"] = [event, event.copy()]
        self.ctx = prepare(self.tables)
        self.assertEqual(apply_update(self.ctx, "mail", event), "duplicate")
        self.assertEqual(len(self.ctx["tickets"]["A", "one"]), 1)
        self.assertEqual(len(self.ctx["tickets_by_recipient"]["A", self.address]), 1)
        self.compare()

    def test_detachment_and_targeted_insert(self):
        self.insert(self.mail(1, to="two@example.test"))
        other = self.compare(login="two@example.test")
        bucket = self.ctx["tickets"]["A", "two"]
        event = self.mail()
        prior = self.insert(event)
        saved = deepcopy(prior)
        event.update(id="mutated", body="changed", to="elsewhere")
        self.assertEqual(self.compare(), saved)
        self.insert(self.mail(10, None))
        self.assertEqual(prior, saved)
        self.assertIs(bucket, self.ctx["tickets"]["A", "two"])
        self.assertEqual(self.compare(login="two@example.test"), other)

    def test_metrics_and_no_disk_reads(self):
        with patch("pathlib.Path.open", side_effect=AssertionError("unexpected file access")):
            self.insert(self.mail())
            self.insert(self.mail(10, None))
        counts = self.ctx["update_metrics"]["mail"]
        self.assertEqual((counts["boarding"], counts["cancellation"]), (1, 1))
        self.assertEqual((counts["alias_candidates"], counts["passage_candidates"]), (4, 3))
        self.assertEqual(counts["disk_rereads"], 0)
        self.assertNotIn("PRIVATE_BODY", repr(self.ctx))

    def test_failed_source_write_restores_both_indexes(self):
        class FailingRegistry(dict):
            def __setitem__(self, key, value):
                raise RuntimeError("simulated write failure")

        self.insert(self.mail())
        original = self.ctx["sources"]
        self.ctx["sources"] = FailingRegistry(original)
        before = deepcopy(self.ctx["tickets"]), deepcopy(self.ctx["tickets_by_recipient"])
        with self.assertRaises(RuntimeError):
            apply_update(self.ctx, "mail", self.mail(10))
        self.assertEqual(self.ctx["sources"], original)
        self.assertEqual((self.ctx["tickets"], self.ctx["tickets_by_recipient"]), before)
        self.assertEqual(self.ctx["update_metrics"]["mail"]["accepted"], 1)
        self.ctx["sources"] = original
        self.assertEqual(self.insert(self.mail(10))["passage"]["mail"], "10")

    def test_dispatch_then_reboarding_after_revocation(self):
        self.insert(self.mail(1, to="two@example.test"))
        other = self.compare(login="two@example.test")
        original = self.insert(self.mail(9))
        saved = deepcopy(original)
        self.assertIsNotNone(original["note"])
        self.assertEqual(self.insert(self.mail(8, None)), saved)
        self.assertEqual(self.insert(self.mail(12, None, received=LATER)), saved)
        stopped = self.insert(self.mail(10, None))
        self.assertEqual(stopped["passage"], dict(mail="10", alias="old", trip=None))
        self.assertIsNone(stopped["decision"])
        self.assertIsNone(stopped["note"])

        self.assertEqual(revoke_note(self.ctx, "A", "one", "n", NOW), "accepted")
        self.tables["notes"][0]["forgot"] = NOW
        self.assertEqual(self.compare(), stopped)
        marshal = dict(self.tables["dispatch"][-1], id="m2", kind="marshal", status="confirmed")
        self.assertEqual(apply_update(self.ctx, "dispatch", marshal), "accepted")
        self.tables["dispatch"].append(marshal)
        self.assertEqual(self.compare(), stopped)
        restored = self.insert(self.mail(11, "other"))
        self.assertEqual(restored["passage"], dict(mail="11", alias="old", trip="other"))
        self.assertEqual(restored["decision"], dict(route="R2", gate=7, sheet="s2", marshal="m2"))
        self.assertIsNone(restored["note"])
        self.assertEqual(original, saved)
        self.assertEqual(self.compare(login="two@example.test"), other)
