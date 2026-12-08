from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bounded_authority import (
    Authority, Denied, Identity, Ledger, Order, Router, Task, accept_research, consent_update,
    execution_request, grant_application, research_request, spending_permit, submission,
)


class FlowTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ledger.sqlite"
        self.db = Ledger(self.path)
        self.owner, self.a, self.b, self.ta = [Identity() for _ in range(4)]
        self.task = Task("router-1", "T42", self.owner.public_key, self.a.public_key,
                         self.b.public_key, "credits", 100)
        self.order = Order("O42", "laptop", "INV42", "vendor", 90)
        self.now = 1000
        self.issuer = Authority(self.db, self.task.domain, self.ta, clock=lambda: self.now)
        self.router = Router(self.db, self.task.domain, self.ta.public_key, clock=lambda: self.now)
        self.db.register(self.task)
        self.db.fund(self.task.owner, "credits", 150)

    def issue(self, initiator=None, applicant=None, order=None):
        req = execution_request(initiator or self.a, self.task, order or self.order, 1100)
        return self.issuer.issue("T42", req, grant_application(applicant or self.b, req))

    def approve(self):
        self.db.record_approval(self.task, self.order)
        return self.issue(), spending_permit(self.owner, self.task, self.order, 1100)

    def pay(self, grant, permit, signer=None):
        return self.router.execute("T42", grant, permit, submission(signer or self.b, grant, permit))

    def state(self):
        with self.db.transaction() as con:
            receipts = con.execute("SELECT count(*) FROM payments").fetchone()[0]
            balances = dict(con.execute("SELECT account, units FROM balances"))
        return receipts, balances

    def test_enrollment_checks_decoded_role_keys(self):
        for key in (self.task.owner.upper(), "", "not-hex", "00", None):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.db.register(replace(self.task, task_id="new", coordinator=key))
        distinct = replace(self.task, task_id="new", coordinator=self.task.coordinator.upper())
        self.db.register(distinct)
        self.db.record_approval(distinct, self.order)

    def test_legacy_role_validation_preserves_receipt_lookup(self):
        grant, permit = self.approve()
        receipt = self.pay(grant, permit)
        historical = replace(self.task, coordinator=self.task.owner.upper())
        with self.db.transaction() as con:
            con.execute("UPDATE tasks SET policy=? WHERE domain=? AND id=?",
                        (json.dumps(asdict(historical)), self.task.domain, self.task.task_id))
        with self.assertRaisesRegex(Denied, "Invalid enrolled role keys"):
            self.db.record_approval(historical, self.order)
        self.assertEqual(self.db.receipt_for_task(self.task.domain, self.task.task_id), receipt)

    def test_research_delegation_does_not_authorize_settlement(self):
        deleg = research_request(self.task, self.a)
        accept_research(self.task, deleg, self.b.public_key)
        with self.assertRaises(Denied):
            accept_research(self.task, deleg, self.a.public_key)
        with self.assertRaises(Denied):
            self.issue()
        self.assertEqual(self.state(), (0, {self.task.owner: 150}))

    def test_research_and_execution_require_registered_signers(self):
        with self.assertRaises(Denied):
            accept_research(self.task, research_request(self.task, self.b), self.b.public_key)
        self.approve()
        for kwargs in ({"initiator": self.b}, {"applicant": self.a}):
            with self.subTest(kwargs=kwargs), self.assertRaises(Denied):
                self.issue(**kwargs)

    def test_both_independent_approvals_and_exact_caller(self):
        g, p = self.approve()
        for grant, permit, signer in [(g, {}, self.b), ({}, p, self.b), (p, g, self.b),
                                      (g, spending_permit(self.a, self.task, self.order, 1100), self.b),
                                      (g, p, self.a)]:
            with self.assertRaises(Denied):
                self.pay(grant, permit, signer)
        self.assertEqual(self.state(), (0, {self.task.owner: 150}))

    def test_exact_business_fields_and_router(self):
        g, _ = self.approve()
        for field, value in [("recipient", "vendor2"), ("amount", 80), ("invoice", "INV43"),
                             ("item", "tablet"), ("order_id", "O43")]:
            other = replace(self.order, **{field: value})
            with self.subTest(field=field):
                with self.assertRaises(Denied):
                    self.issue(order=other)
                with self.assertRaises(Denied):
                    self.pay(g, spending_permit(self.owner, self.task, other, 1100))
        with self.assertRaises(Denied):
            self.pay(g, spending_permit(self.owner, replace(self.task, domain="router-2"), self.order, 1100))

    def test_order_is_immutable_and_within_budget(self):
        for amount in [101, -5, 0, 1.5, True]:
            with self.assertRaises(Denied):
                self.db.record_approval(self.task, replace(self.order, amount=amount))
        self.approve()
        with self.assertRaises(Denied):
            self.db.record_approval(self.task, replace(self.order, amount=80))

    def test_expiry_at_deadline(self):
        g, p = self.approve()
        with self.assertRaises(Denied):
            self.pay(g, spending_permit(self.owner, self.task, self.order, self.now))
        self.now += 60
        with self.assertRaises(Denied):
            self.pay(g, p)

    def test_receiver_rechecks_revocation_after_grant(self):
        g, p = self.approve()
        self.db.revoke(self.task)
        with self.assertRaises(Denied):
            self.pay(g, p)
        self.assertEqual(self.state(), (0, {self.task.owner: 150}))

    def test_concurrent_submissions_restart_and_order_replay(self):
        g, p = self.approve()
        g2 = self.issue()
        def attempt(i):
            try:
                self.pay(g if i % 2 else g2, p)
                return 1
            except Denied:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 1)
        self.router = Router(Ledger(self.path), self.task.domain, self.ta.public_key, clock=lambda: self.now)
        with self.assertRaises(Denied):
            self.pay(g, p)
        self.assertEqual(self.state(), (1, {self.task.owner: 60, "vendor": 90}))

    def test_signed_hold_release_and_replay(self):
        grant, permit = self.approve()
        def update(revision, held, signer=None):
            message = consent_update(signer or self.a, self.task, revision, held)
            return self.db.set_consent(self.task.domain, self.task.task_id, message)

        with self.assertRaises(Denied):
            update(1, True, self.b)
        self.assertEqual(update(2, True), {"status": "held", "revision": 2})
        self.assertEqual(update(2, True)["status"], "held")
        for revision in (1, 2):
            with self.assertRaises(Denied):
                update(revision, False)
        with self.assertRaisesRegex(Denied, "on hold"):
            self.pay(grant, permit)
        self.assertEqual(self.state(), (0, {self.task.owner: 150}))
        self.assertEqual(update(3, False)["status"], "released")
        receipt = self.pay(grant, permit)
        self.assertEqual(update(4, True), {"status": "already_paid", "receipt": receipt})

    def test_hold_racing_settlement_matches_receipt(self):
        grant, permit = self.approve()
        hold = consent_update(self.a, self.task, 1, True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            payment = pool.submit(self.pay, grant, permit)
            result = pool.submit(self.db.set_consent, self.task.domain, self.task.task_id, hold).result()
        if result["status"] == "held":
            with self.assertRaises(Denied):
                payment.result()
            self.assertEqual(self.state(), (0, {self.task.owner: 150}))
        else:
            self.assertEqual(result, {"status": "already_paid", "receipt": payment.result()})
            self.assertEqual(self.state(), (1, {self.task.owner: 60, "vendor": 90}))

    def test_cancellation_reports_outcome(self):
        self.assertEqual(self.db.revoke(replace(self.task, task_id="missing")), {"status": "unknown"})
        grant, permit = self.approve()
        receipt = self.pay(grant, permit)
        self.assertEqual(self.db.revoke(self.task), {"status": "already_paid", "receipt": receipt})

    def test_failed_payment_does_not_consume_approvals(self):
        g, p = self.approve()
        with self.db.transaction() as con:
            con.execute("UPDATE balances SET units=50")
        with self.assertRaises(Denied):
            self.pay(g, p)
        self.assertEqual(self.state(), (0, {self.task.owner: 50}))
        with self.db.transaction() as con:
            con.execute("UPDATE balances SET units=100")
        receipt = self.pay(g, p)
        self.assertEqual(self.db.receipt(receipt["id"])["order"], asdict(self.order))


if __name__ == "__main__":
    unittest.main()
