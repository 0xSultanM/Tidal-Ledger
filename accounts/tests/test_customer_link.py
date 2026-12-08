"""WP-1.4: the one-to-many link between a login and its CRM record."""

from datetime import date

from django.contrib.auth import get_user_model
from django.db import models
from django.test import TestCase

from accounts.models import Role
from support.models import Customer

User = get_user_model()


class UserCustomerLinkTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Chowdhury Distribution",
            company="Chowdhury Distribution Ltd",
            email="chowdhury@example.com",
            area="Sylhet",
            since=date(2020, 1, 10),
        )

    def test_link_resolves_in_both_directions(self):
        user = User.objects.create_user(
            email="customer@example.com",
            name="Chowdhury Buyer",
            password="testpass123",
            role=Role.CUSTOMER,
            customer=self.customer,
        )
        self.assertEqual(user.customer, self.customer)
        self.assertEqual(list(self.customer.users.all()), [user])

    def test_customer_link_is_optional(self):
        staff = User.objects.create_user(
            email="staff@example.com",
            name="Staff",
            password="testpass123",
            role=Role.SUPPORT,
        )
        self.assertIsNone(staff.customer)

    def test_customer_fk_is_set_null_on_delete(self):
        # Assert the behaviour contract without triggering cross-app cascades
        # (finance/sales also reference Customer and migrate in sibling lanes).
        field = User._meta.get_field("customer")
        self.assertIs(field.remote_field.on_delete, models.SET_NULL)
        self.assertTrue(field.null)
        self.assertTrue(field.blank)