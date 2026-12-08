"""Invoice forms (WP-2.7 — H8).

The header form is a plain ``Form`` and the lines are an inline formset, so the
only write path stays ``finance.services.create_invoice()`` (03 §2.2). This
module lives beside ``forms.py`` instead of inside it because WP-2.6 owns
``finance/forms.py`` in the same wave (03 WP-2.7 collision note).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from finance.models import Invoice, InvoiceLine
from inventory.models import StockItem
from support.models import Customer


def _default_due_on():
    return timezone.localdate() + timedelta(days=30)


class InvoiceForm(forms.Form):
    """Customer, dates and tax for a new invoice (lines live in the formset)."""

    customer = forms.ModelChoiceField(
        label="Customer",
        queryset=Customer.objects.none(),
        empty_label="Select a customer…",
    )
    issued_on = forms.DateField(
        label="Issue date",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    due_on = forms.DateField(
        label="Due date",
        initial=_default_due_on,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    tax = forms.DecimalField(
        label="Tax (BDT)",
        max_digits=12,
        decimal_places=2,
        required=False,
        initial=Decimal("0.00"),
        min_value=Decimal("0.00"),
        widget=forms.NumberInput(
            attrs={"step": "0.01", "min": "0.00", "inputmode": "decimal"}
        ),
        help_text="Added on top of the line subtotal.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Active customers only; the demo seeds 10 of them.
        self.fields["customer"].queryset = Customer.objects.filter(
            is_active=True
        ).order_by("name", "company")

    def clean_tax(self):
        return self.cleaned_data.get("tax") or Decimal("0.00")

    def clean(self):
        cleaned = super().clean()
        issued_on = cleaned.get("issued_on")
        due_on = cleaned.get("due_on")
        if issued_on and due_on and due_on < issued_on:
            self.add_error("due_on", "The due date cannot precede the issue date.")
        return cleaned


class InvoiceLineForm(forms.ModelForm):
    """One invoice line. ``stock_item`` is optional for free-text services."""

    class Meta:
        model = InvoiceLine
        fields = ["stock_item", "description", "quantity", "unit_price"]
        widgets = {
            "description": forms.TextInput(
                attrs={"placeholder": "Item or service description"}
            ),
            "quantity": forms.NumberInput(
                attrs={"min": "1", "step": "1", "inputmode": "numeric"}
            ),
            "unit_price": forms.NumberInput(
                attrs={"min": "0.00", "step": "0.01", "inputmode": "decimal"}
            ),
        }
        labels = {
            "stock_item": "Stock item (optional)",
            "description": "Description",
            "quantity": "Qty",
            "unit_price": "Unit price (BDT)",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stock_item"].required = False
        self.fields["stock_item"].empty_label = "— free text —"
        self.fields["stock_item"].queryset = StockItem.objects.order_by(
            "name", "sku"
        )
        # A stock item alone is enough; the cleaner copies its name across.
        self.fields["description"].required = False

    def clean(self):
        cleaned = super().clean()
        stock_item = cleaned.get("stock_item")
        description = (cleaned.get("description") or "").strip()
        if not description and stock_item is not None:
            description = f"{stock_item.name} ({stock_item.sku})"
        cleaned["description"] = description

        if cleaned.get("DELETE"):
            return cleaned
        if description and cleaned.get("unit_price") is None:
            self.add_error("unit_price", "Enter a unit price for this line.")
        if description and cleaned.get("quantity") is None:
            self.add_error("quantity", "Enter a quantity for this line.")
        return cleaned


class BaseInvoiceLineFormSet(BaseInlineFormSet):
    """Require at least one non-deleted line (02 §4.3 error summary)."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        filled = 0
        for form in self.forms:
            data = form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            if data.get("description") or data.get("stock_item"):
                filled += 1
        if filled < 1:
            raise forms.ValidationError("Add at least one invoice line.")


InvoiceLineFormSet = inlineformset_factory(
    Invoice,
    InvoiceLine,
    form=InvoiceLineForm,
    formset=BaseInvoiceLineFormSet,
    fields=["stock_item", "description", "quantity", "unit_price"],
    extra=3,
    can_delete=True,
)