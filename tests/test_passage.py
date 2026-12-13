import unittest

from starter import answer, parse_ticket, prepare


DAY = "2026-12-14"
BOARD = f"Pass 9 | Board bus | {DAY}"
CANCEL = f"Pass 10 | Cancel | {DAY}"


class PassageTests(unittest.TestCase):
    def setUp(self):
        self.staff = dict(org="A", staff="one", active=True)
        self.login = dict(org="A", staff="one", id="login", email="user@example.test",
                          start=DAY + "T07:00+05:30", end=None)
        self.alias = dict(self.login, id="recipient", email="old@example.test")
        self.mail = dict(org="A", id="first", sender="tickets@tamarind.example",
                         to=self.alias["email"].upper(), body=BOARD,
                         sent=DAY + "T08:00+05:30", received=DAY + "T09:00+05:30")
        self.tables = dict(staff=[self.staff], aliases=[self.login, self.alias],
                           mail=[self.mail])
        self.question = dict(org="A", login=self.login["email"], at=self.mail["received"])
        self.proof = dict(mail="first", alias="recipient", trip="bus")

    def passage(self, **changes):
        result = answer(dict(self.question, **changes), prepare(self.tables))
        self.assertIsNone(result["decision"])
        self.assertIsNone(result["note"])
        return result["passage"]

    def test_board(self):
        self.assertEqual(parse_ticket(BOARD + "\r\nDetails", DAY), (9, "bus"))
        self.assertEqual(self.passage(), self.proof)

    def test_cancel(self):
        self.assertEqual(parse_ticket(CANCEL, DAY), (10, None))

    def test_malformed(self):
        for body in ("", "> " + BOARD, "Fwd: " + BOARD, BOARD + " extra",
                     BOARD.replace("9", "-9"), BOARD.replace("bus", "two tokens"),
                     CANCEL.replace("Cancel", "Cancel bus")):
            with self.subTest(body=body):
                self.assertIsNone(parse_ticket(body, DAY))

    def test_later_line(self):
        self.assertIsNone(parse_ticket("Forwarded message\n" + BOARD, DAY))

    def test_wrong_day(self):
        self.mail["body"] = BOARD.replace(DAY, "2026-12-13")
        self.assertIsNone(self.passage())

    def test_exact_sender(self):
        self.assertEqual(self.passage(), self.proof)
        self.mail["sender"] = "tickets@tamarind-ops.example"
        self.assertIsNone(self.passage())

    def test_delayed_receipt(self):
        self.assertIsNone(self.passage(at=DAY + "T08:59+05:30"))

    def test_future_send(self):
        self.mail["sent"] = DAY + "T09:01+05:30"
        self.assertIsNone(self.passage())

    def test_transfer_in_transit(self):
        self.alias["end"] = DAY + "T08:30+05:30"
        self.tables["staff"].append(dict(self.staff, staff="two"))
        self.tables["aliases"].append(dict(self.alias, id="new", staff="two",
                                           start=self.alias["end"], end=None))
        self.assertEqual(self.passage(), self.proof)
        self.assertIsNone(self.passage(login=self.alias["email"]))

    def test_ambiguous_recipient(self):
        self.tables["aliases"].append(dict(self.alias, id="another"))
        self.assertIsNone(self.passage())

    def test_numeric_rank(self):
        self.tables["mail"].append(dict(self.mail, id="ten", body=BOARD.replace("9", "10"),
                                         sent=DAY + "T07:59+05:30"))
        self.assertEqual(self.passage(), dict(self.proof, mail="ten"))

    def test_latest_sent_wins_despite_earlier_receipt(self):
        self.tables["mail"].append(dict(self.mail, id="later", sent=DAY + "T02:31Z",
                                         received=DAY + "T08:02+05:30"))
        self.assertEqual(self.passage(), dict(self.proof, mail="later"))

    def test_winning_cancellation(self):
        self.tables["mail"].append(dict(self.mail, id="stop", body=CANCEL,
                                         sent=self.question["at"]))
        self.assertEqual(self.passage(), dict(self.proof, mail="stop", trip=None))

    def test_organisation_isolation(self):
        self.tables["staff"].append(dict(self.staff, org="B"))
        self.tables["aliases"].append(dict(self.alias, org="B", id="foreign"))
        self.mail["org"] = "B"
        self.assertIsNone(self.passage())

    def test_replay_and_conflicting_tie(self):
        self.tables["mail"].append(self.mail.copy())
        self.assertEqual(self.passage(), self.proof)
        self.tables["mail"].append(dict(self.mail, id="other", body=BOARD.replace("Board bus", "Cancel")))
        self.assertIsNone(self.passage())
