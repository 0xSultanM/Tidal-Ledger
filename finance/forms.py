"""Finance forms (WP-2.2) — ledger entry + budget CRUD.

The ledger form is deliberately a plain ``Form``: its only write path is
``finance.services.post_ledger()`` (03 §2.2 — business logic never lives in a
view or a ``ModelForm.save()``). The budget form is a ``ModelForm`` because a
budget is a plain configuration row with no ledger side effects.
"""

from decimal import Decimal

from django import forms
from django.utils import timezone

from finance.models import Budget, FinanceType


class LedgerEntryForm(forms.Form):
    """Collect the five ledger fields; :func:`finance.views_ledger.ledger_create`
    hands the cleaned values to ``post_ledger()``.
    """

    type = forms.ChoiceField(
        label="Type",
        choices=FinanceType.choices,
        widget=forms.Select,
    )
    amount = forms.DecimalField(
        label="Amount (BDT)",
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(
            attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"}
        ),
    )
    date = forms.DateField(
        label="Date",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    description = forms.CharField(
        label="Description",
        max_length=255,
        widget=forms.TextInput(
            attrs={"placeholder": "e.g. November shop rent"}
        ),
    )
    counterparty = forms.CharField(
        label="Counterparty",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "Customer or supplier name (optional)"}
        ),
    )


class BudgetForm(forms.ModelForm):
    """Create/edit a category budget. ``month`` blank = annual budget."""

    class Meta:
        model = Budget
        fields = ["category", "year", "month", "amount"]
        widgets = {
            "category": forms.TextInput(
                attrs={"placeholder": "e.g. RENT, LOGISTICS, MISC_EXPENSE"}
            ),
            "year": forms.NumberInput(attrs={"min": "2000", "max": "2100"}),
            "month": forms.NumberInput(attrs={"min": "1", "max": "12"}),
            "amount": forms.NumberInput(
                attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"}
            ),
        }
        help_texts = {
            "category": (
                "A finance type such as RENT or LOGISTICS, or any description "
                "word the ledger can match."
            ),
            "month": "Leave blank for an annual budget.",
        }

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount is None or amount <= 0:
            raise forms.ValidationError("Budget amount must be greater than zero.")
        return amount