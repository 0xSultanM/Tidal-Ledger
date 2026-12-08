"""Unit tests for the shared UI template filters (WP-0.3, 02 §3.3/§8)."""

from datetime import date, datetime
from decimal import Decimal

from django.test import SimpleTestCase

from core.templatetags.ui import badge_class, dmy, dot_label, taka


class TakaFilterTests(SimpleTestCase):
    def test_decimal_formats_with_symbol_and_thousands_separator(self):
        self.assertEqual(taka(Decimal("12500")), "৳ 12,500.00")

    def test_string_and_int_inputs_are_accepted(self):
        self.assertEqual(taka("12500"), "৳ 12,500.00")
        self.assertEqual(taka(12500), "৳ 12,500.00")

    def test_rounds_half_up_to_two_places(self):
        self.assertEqual(taka(Decimal("0.005")), "৳ 0.01")
        self.assertEqual(taka(Decimal("482500.50")), "৳ 482,500.50")

    def test_none_and_garbage_never_raise(self):
        self.assertEqual(taka(None), "৳ 0.00")
        self.assertEqual(taka(""), "৳ 0.00")
        self.assertEqual(taka("not-money"), "৳ 0.00")


class DmyFilterTests(SimpleTestCase):
    def test_date_formats_as_dd_mm_yyyy(self):
        self.assertEqual(dmy(date(2026, 12, 8)), "08/12/2026")

    def test_datetime_uses_its_date_part(self):
        self.assertEqual(dmy(datetime(2026, 12, 8, 14, 30)), "08/12/2026")

    def test_none_is_blank(self):
        self.assertEqual(dmy(None), "")


class BadgeClassTests(SimpleTestCase):
    def test_ticket_status(self):
        self.assertEqual(badge_class("OPEN"), "badge--blue")
        self.assertEqual(badge_class("IN_PROGRESS"), "badge--teal")
        self.assertEqual(badge_class("WAITING_CUSTOMER"), "badge--amber")
        self.assertEqual(badge_class("RESOLVED"), "badge--green")

    def test_order_status(self):
        self.assertEqual(badge_class("DELIVERED"), "badge--green")
        self.assertEqual(badge_class("AT_CUSTOMS"), "badge--amber")
        self.assertEqual(badge_class("CANCELLED"), "badge--red")

    def test_sales_stage(self):
        self.assertEqual(badge_class("NEW_LEAD"), "badge--gray")
        self.assertEqual(badge_class("QUALIFIED"), "badge--teal")
        self.assertEqual(badge_class("WON"), "badge--green")
        self.assertEqual(badge_class("LOST"), "badge--red")

    def test_stock_and_aging(self):
        self.assertEqual(badge_class("LOW_STOCK"), "badge--amber")
        self.assertEqual(badge_class("OUT_OF_STOCK"), "badge--red")
        self.assertEqual(badge_class("OVERDUE"), "badge--red")

    def test_unknown_value_and_none_fall_back_to_gray(self):
        self.assertEqual(badge_class("SOMETHING_ELSE"), "badge--gray")
        self.assertEqual(badge_class(None), "badge--gray")
        self.assertEqual(badge_class(""), "badge--gray")


class DotLabelTests(SimpleTestCase):
    def test_snake_case_becomes_words(self):
        self.assertEqual(dot_label("IN_PROGRESS"), "In Progress")
        self.assertEqual(dot_label("WAITING_CUSTOMER"), "Waiting Customer")
        self.assertEqual(dot_label("NEW_LEAD"), "New Lead")

    def test_known_acronym_labels_are_preserved(self):
        self.assertEqual(dot_label("OUT_OF_STOCK"), "Out of Stock")
        self.assertEqual(dot_label("AT_CUSTOMS"), "At Customs")
        self.assertEqual(dot_label("HR_FINANCE"), "HR / Finance")

    def test_none_is_blank(self):
        self.assertEqual(dot_label(None), "")