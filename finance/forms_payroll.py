"""Payroll forms (WP-2.10 — H1).

Two small forms keep the payroll views thin (03 §2.2):

* :class:`EmployeeForm` — the employee CRUD fields from 01 §4.4.
* :class:`PayrollPeriodForm` — month/year validation for the bulk "Run
  payroll" action. Duplicate ``(employee, month, year)`` runs are not a form
  concern here: the bulk action skips existing rows and reports the count;
  ``PayrollRun``'s ``unique_together`` remains the database backstop.

Nothing here writes to the ledger; processing lives in
``finance.services.process_payroll_run()`` / ``mark_payroll_paid()``.
"""

from __future__ import annotations

import calendar
from decimal import Decimal

from django import forms
from django.utils import timezone

from finance.models import Employee


def _month_choices():
    return [
        (month, f"{calendar.month_name[month]} ({month:02d})")
        for month in range(1, 13)
    ]


class EmployeeForm(forms.ModelForm):
    """Create/edit one employee. ``is_active`` is the deactivate switch."""

    class Meta:
        model = Employee
        fields = [
            "name",
            "designation",
            "phone",
            "email",
            "basic_salary",
            "joined_on",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Md. Jasim Uddin"}),
            "designation": forms.TextInput(
                attrs={"placeholder": "e.g. Accounts Officer"}
            ),
            "phone": forms.TextInput(
                attrs={"placeholder": "+8801XXXXXXXXX", "inputmode": "tel"}
            ),
            "email": forms.EmailInput(attrs={"placeholder": "name@example.com"}),
            "basic_salary": forms.NumberInput(
                attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"}
            ),
            "joined_on": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "basic_salary": "Basic salary (BDT)",
            "joined_on": "Joined on",
            "is_active": "Active employee",
        }
        help_texts = {
            "basic_salary": "Used as the gross pay for each monthly run.",
            "is_active": "Inactive employees are skipped by Run payroll.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # New employees start today unless the caller supplied a date.
        if not self.instance.pk:
            self.fields["joined_on"].initial = timezone.localdate
        self.fields["phone"].required = False
        self.fields["email"].required = False

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError("Enter the employee's name.")
        return name

    def clean_designation(self):
        designation = (self.cleaned_data.get("designation") or "").strip()
        if not designation:
            raise forms.ValidationError("Enter a designation.")
        return designation

    def clean_basic_salary(self):
        salary = self.cleaned_data.get("basic_salary")
        if salary is None or salary <= Decimal("0.00"):
            raise forms.ValidationError("Basic salary must be greater than zero.")
        return salary


class PayrollPeriodForm(forms.Form):
    """Month/year for the bulk run; defaults to the current month."""

    month = forms.TypedChoiceField(
        label="Month",
        choices=_month_choices,
        coerce=int,
        empty_value=None,
    )
    year = forms.IntegerField(
        label="Year",
        min_value=2000,
        max_value=2100,
        widget=forms.NumberInput(attrs={"min": "2000", "max": "2100"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["month"].initial = today.month
        self.fields["year"].initial = today.year