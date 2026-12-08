"""Model-level tests for the sales pipeline schema (WP-1.3)."""

from datetime import date
from decimal import Decimal
from itertools import count

from django.apps import apps
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.models import User
from sales.models import SalesOpportunity, SalesStage, StageEvent

_seq = count(1)


def _sample_value(field):
    if field.choices:
        return field.choices[0][0]
    internal = field.get_internal_type()
    if internal in {"CharField", "TextField", "SlugField"}:
        return f"Test {next(_seq)}"
    if internal == "EmailField":
        return f"test{next(_seq)}@example.com"
    if internal in {
        "IntegerField",
        "BigIntegerField",
        "SmallIntegerField",
        "PositiveIntegerField",
        "PositiveSmallIntegerField",
        "PositiveBigIntegerField",
    }:
        return next(_seq)
    if internal == "DecimalField":
        return Decimal("10.00")
    if internal == "DateField":
        return date(2027, 1, 1)
    if internal == "DateTimeField":
        return timezone.now()
    if internal == "BooleanField":
        return True
    if internal == "JSONField":
        return {}
    raise RuntimeError(f"No test factory value for {field.model.__name__}.{field.name}")


def make_model(label, **overrides):
    Model = apps.get_model(label)
    values = {}
    for field in Model._meta.concrete_fields:
        if field.auto_created or field.primary_key:
            continue
        if field.name in overrides:
            continue
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue
        if field.has_default() or field.null:
            continue
        if field.is_relation:
            raise RuntimeError(
                f"Required FK {label}.{field.name} needs an explicit override"
            )
        values[field.name] = _sample_value(field)
    values.update(overrides)
    return Model.objects.create(**values)


class SalesStageTests(SimpleTestCase):
    def test_stage_values_are_exact(self):
        self.assertEqual(
            list(SalesStage.values),
            [
                "NEW_LEAD",
                "CONTACTED",
                "QUALIFIED",
                "PROPOSAL_SENT",
                "NEGOTIATION",
                "WON",
                "LOST",
            ],
        )


class StageTransitionTests(TestCase):
    def setUp(self):
        self.customer = make_model("support.Customer")
        self.owner = User.objects.create_user(
            email="marketing@example.com", name="Sadia Islam", password="Demo12345!"
        )
        self.opportunity = SalesOpportunity.objects.create(
            customer=self.customer,
            title="Annual LED panel restock",
            amount=Decimal("420000.00"),
            stage=SalesStage.NEW_LEAD,
            expected_close_date=date(2027, 3, 5),
            owner=self.owner,
        )

    def test_update_stage_writes_stage_event(self):
        event = self.opportunity.update_stage(SalesStage.CONTACTED, user=self.owner)
        self.assertIsNotNone(event)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.CONTACTED)
        self.assertEqual(self.opportunity.stage_events.count(), 1)
        event.refresh_from_db()
        self.assertEqual(event.from_stage, SalesStage.NEW_LEAD)
        self.assertEqual(event.to_stage, SalesStage.CONTACTED)
        self.assertEqual(event.user, self.owner)

    def test_update_stage_is_noop_when_unchanged(self):
        result = self.opportunity.update_stage(SalesStage.NEW_LEAD, user=self.owner)
        self.assertIsNone(result)
        self.assertEqual(self.opportunity.stage_events.count(), 0)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.NEW_LEAD)

    def test_closing_a_deal_stamps_closed_at(self):
        self.opportunity.update_stage(SalesStage.WON, user=self.owner)
        self.opportunity.refresh_from_db()
        self.assertIsNotNone(self.opportunity.closed_at)

    def test_stage_event_user_is_optional(self):
        self.opportunity.update_stage(SalesStage.LOST)
        event = StageEvent.objects.get(opportunity=self.opportunity)
        self.assertIsNone(event.user)
        self.assertEqual(event.to_stage, SalesStage.LOST)

    def test_opportunity_amount_keeps_paise(self):
        self.assertEqual(self.opportunity.amount, Decimal("420000.00"))


class TimestampConventionTests(SimpleTestCase):
    def test_every_sales_model_has_created_and_updated_at(self):
        for model in (SalesOpportunity, StageEvent):
            names = {field.name for field in model._meta.fields}
            self.assertIn("created_at", names, model.__name__)
            self.assertIn("updated_at", names, model.__name__)