"""WP-2.12 — the ERP money trail, asserted to the last paisa.

This is the Django half of the ten-minute demo story (03 §7 steps 2–4):

    low stock → import order → receive → purchase ledger
              → supplier bill (payable) → paid
              → customer invoice → receivable → receipt

Accounting model (deliberate, because the frozen schema has no payable-creation
service and no Invoice↔Receivable FK):

* **Import receipts are cash-basis.** ``receive_order()`` posts exactly one
  ``PURCHASE_PAYMENT`` for the received lines at the moment the stock lands.
  That is the cash outflow the demo shows in the ledger.
* **Supplier bills are accrual.** A ``Payable`` is the money owed on a bill
  that is *not* the import receipt; ``mark_paid()`` posts its own
  ``PURCHASE_PAYMENT`` when it is settled. The two outflows are independent
  business events, so the test deliberately creates both and expects two
  ``PURCHASE_PAYMENT`` rows (৳1,000.00 + ৳500.00 = ৳1,500.00).
* **Invoices are accrual too.** ``issue_invoice()`` creates exactly one
  ``Receivable``; ``record_receipt()`` posts the matching ``SALES_RECEIPT``.

Every number below is a :class:`~decimal.Decimal`; the test never compares
floats, and it re-calls each service to prove the guards and idempotency keep
the ledger from double-posting.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Count, Sum
from django.test import TestCase

from finance.models import (
    INFLOW_TYPES,
    FinanceType,
    Invoice,
    LedgerEntry,
    Payable,
    PayStatus,
    Receivable,
)
from finance.services import (
    create_invoice,
    issue_invoice,
    mark_paid,
    record_receipt,
)
from inventory.models import StockItem
from supplychain.models import OrderKind, OrderStatus, Supplier
from supplychain.services import create_order, receive_order
from support.models import Customer


class MoneyTrailTestCase(TestCase):
    """One test, one continuous story — the M2 gate's money-trail proof."""

    def setUp(self):
        self.today = date(2027, 3, 15)

        # Stock starts below its reorder level: the demo's "needs import" row.
        self.stock = StockItem.objects.create(
            name="LED Panel Light 40W",
            sku="EG-001",
            quantity=2,
            reorder_level=10,
            location="Dhaka Central Warehouse",
        )
        self.supplier = Supplier.objects.create(
            name="Shenzhen Guanghua Electronics Co.",
            country="China",
            kind="INTERNATIONAL",
        )
        self.customer = Customer.objects.create(
            name="Rakib Hasan",
            company="Rahman Traders",
            email="rakib@rahmantraders.com.bd",
            since=date(2025, 1, 1),
        )

    def test_money_trail_balances_to_zero(self):
        # ------------------------------------------------------------------
        # 1. Low stock → import order (PLACED) via the service
        # ------------------------------------------------------------------
        self.assertEqual(self.stock.quantity, 2)
        self.assertEqual(self.stock.status, "LOW_STOCK")

        order = create_order(
            self.supplier.pk,
            [
                {
                    "stock_item": self.stock,
                    "description": self.stock.name,
                    "quantity": 10,
                    "unit_price": Decimal("100.00"),
                }
            ],
            kind=OrderKind.IMPORT,
            region="Dhaka",
            expected_date=self.today + timedelta(days=14),
        )
        order.refresh_from_db()

        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(order.amount, Decimal("1000.00"))
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.item_total, Decimal("1000.00"))
        self.assertEqual(LedgerEntry.objects.count(), 0)

        # ------------------------------------------------------------------
        # 2. Ship: PLACED → IN_TRANSIT → AT_CUSTOMS (direct saves as views do)
        # ------------------------------------------------------------------
        order.status = OrderStatus.IN_TRANSIT
        order.save(update_fields=["status", "updated_at"])
        order.status = OrderStatus.AT_CUSTOMS
        order.save(update_fields=["status", "updated_at"])
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.AT_CUSTOMS)

        # ------------------------------------------------------------------
        # 3. Receive → stock 12 and exactly ONE cash-basis purchase payment
        # ------------------------------------------------------------------
        receive_order(order.pk)

        self.stock.refresh_from_db()
        order.refresh_from_db()

        self.assertEqual(self.stock.quantity, 12)
        self.assertEqual(self.stock.status, "IN_STOCK")
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(order.amount, Decimal("1000.00"))

        purchase = LedgerEntry.objects.filter(
            type=FinanceType.PURCHASE_PAYMENT
        )
        self.assertEqual(purchase.count(), 1)
        purchase_entry = purchase.get()
        self.assertEqual(purchase_entry.amount, Decimal("1000.00"))
        self.assertEqual(purchase_entry.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(
            purchase_entry.description,
            f"Purchase {order.reference} from {self.supplier.name}",
        )
        self.assertEqual(purchase_entry.counterparty, self.supplier.name)
        self.assertEqual(self.stock.movements.count(), 1)
        self.assertEqual(self.stock.movements.get().change, 10)

        # Idempotency: a second receive raises *before* writing anything.
        with self.assertRaises(ValidationError):
            receive_order(order.pk)

        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 12)
        self.assertEqual(
            LedgerEntry.objects.filter(type=FinanceType.PURCHASE_PAYMENT).count(),
            1,
        )
        self.assertEqual(self.stock.movements.count(), 1)

        # ------------------------------------------------------------------
        # 4. Supplier bill (accrual payable) → mark_paid → second outflow
        # ------------------------------------------------------------------
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("500.00"),
            due_date=self.today + timedelta(days=30),
        )
        payable_entry = mark_paid(payable_id=payable.pk)
        payable.refresh_from_db()

        self.assertEqual(payable.status, PayStatus.PAID)
        self.assertEqual(payable_entry.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(payable_entry.amount, Decimal("500.00"))
        self.assertEqual(payable_entry.payable_id, payable.pk)

        purchase = LedgerEntry.objects.filter(type=FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(purchase.count(), 2)
        self.assertEqual(
            purchase.aggregate(total=Sum("amount"))["total"],
            Decimal("1500.00"),
        )

        # Idempotent: re-marking a paid payable never posts another entry.
        again = mark_paid(payable_id=payable.pk)
        self.assertEqual(again.pk, payable_entry.pk)
        self.assertEqual(
            LedgerEntry.objects.filter(type=FinanceType.PURCHASE_PAYMENT).count(),
            2,
        )

        # ------------------------------------------------------------------
        # 5. Customer invoice (subtotal 1,500.00, tax 0) → one receivable
        # ------------------------------------------------------------------
        invoice = create_invoice(
            self.customer,
            [("LED Panel Light 40W", 10, Decimal("150.00"))],
            tax=Decimal("0.00"),
            issued_on=self.today,
            due_on=self.today + timedelta(days=30),
        )
        invoice.refresh_from_db()

        self.assertEqual(invoice.subtotal, Decimal("1500.00"))
        self.assertEqual(invoice.tax, Decimal("0.00"))
        self.assertEqual(invoice.total, Decimal("1500.00"))
        self.assertEqual(Receivable.objects.count(), 0)

        receivable = issue_invoice(invoice.pk)
        invoice.refresh_from_db()

        self.assertEqual(invoice.status, "SENT")
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(receivable.amount, Decimal("1500.00"))
        self.assertEqual(receivable.status, PayStatus.UNPAID)
        self.assertEqual(receivable.ledger_entries.count(), 0)

        # Re-issuing is idempotent: still exactly one receivable, no ledger row.
        same_receivable = issue_invoice(invoice.pk)
        self.assertEqual(same_receivable.pk, receivable.pk)
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 2)

        # ------------------------------------------------------------------
        # 6. Full receipt → one SALES_RECEIPT and receivable PAID
        # ------------------------------------------------------------------
        receipt = record_receipt(receivable.pk, Decimal("1500.00"))
        receivable.refresh_from_db()

        self.assertEqual(receipt.type, FinanceType.SALES_RECEIPT)
        self.assertEqual(receipt.amount, Decimal("1500.00"))
        self.assertEqual(receipt.receivable_id, receivable.pk)
        self.assertEqual(receivable.status, PayStatus.PAID)

        # A second full receipt is rejected, not double-posted.
        with self.assertRaises(ValidationError):
            record_receipt(receivable.pk, Decimal("1500.00"))

        self.assertEqual(
            LedgerEntry.objects.filter(type=FinanceType.SALES_RECEIPT).count(),
            1,
        )

        # ------------------------------------------------------------------
        # 7. The money trail balances: inflow == outflow, net == 0
        # ------------------------------------------------------------------
        inflow = LedgerEntry.objects.filter(
            type__in=sorted(INFLOW_TYPES)
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        outflow = (
            LedgerEntry.objects.exclude(type__in=sorted(INFLOW_TYPES)).aggregate(
                total=Sum("amount")
            )["total"]
            or Decimal("0.00")
        )

        self.assertEqual(inflow, Decimal("1500.00"))
        self.assertEqual(outflow, Decimal("1500.00"))
        self.assertEqual(inflow - outflow, Decimal("0.00"))

        # Exact row counts per type — nothing else sneaked into the ledger.
        counts_by_type = {
            row["type"]: row["count"]
            for row in LedgerEntry.objects.values("type").annotate(
                count=Count("id")
            )
        }
        self.assertEqual(
            counts_by_type,
            {
                FinanceType.PURCHASE_PAYMENT: 2,
                FinanceType.SALES_RECEIPT: 1,
            },
        )
        self.assertEqual(LedgerEntry.objects.count(), 3)

        # And the documents still agree with the ledger.
        self.assertEqual(
            Invoice.objects.get(pk=invoice.pk).total, Decimal("1500.00")
        )
        self.assertEqual(
            Payable.objects.filter(status=PayStatus.PAID).count(), 1
        )
        self.assertEqual(
            Receivable.objects.filter(status=PayStatus.PAID).count(), 1
        )