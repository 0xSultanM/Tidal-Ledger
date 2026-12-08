"""Inventory forms (M2/M3 — 02 §4.3).

``StockItemForm`` collects the product master fields; the view creates the row
with zero quantity and lets ``inventory.services.update_stock`` record the
opening quantity, so there is one audit-trail path for every quantity change.

``StockAdjustForm`` is the signed-delta form on the detail page. It never
touches the model directly — the view hands the delta to the service.
"""

from django import forms

from inventory.models import StockItem
from supplychain.models import Supplier


class StockItemForm(forms.ModelForm):
    """New product form (M3): master fields + opening quantity."""

    class Meta:
        model = StockItem
        fields = [
            "name",
            "sku",
            "quantity",
            "reorder_level",
            "location",
            "supplier",
            "status",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "field__input",
                    "autocomplete": "off",
                    "placeholder": "e.g. Blue Denim Jacket",
                }
            ),
            "sku": forms.TextInput(
                attrs={
                    "class": "field__input",
                    "autocomplete": "off",
                    "placeholder": "e.g. DEN-001",
                }
            ),
            "quantity": forms.NumberInput(
                attrs={"class": "field__input", "inputmode": "numeric", "min": 0}
            ),
            "reorder_level": forms.NumberInput(
                attrs={"class": "field__input", "inputmode": "numeric", "min": 0}
            ),
            "location": forms.TextInput(
                attrs={
                    "class": "field__input",
                    "autocomplete": "off",
                    "placeholder": "e.g. Dhaka Warehouse",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].label = "Opening quantity"
        self.fields["supplier"].queryset = Supplier.objects.filter(is_active=True)
        self.fields["supplier"].empty_label = "No supplier yet"
        self.fields["status"].help_text = (
            "Incoming and discontinued are kept until changed manually; the "
            "other states are recalculated from the quantity."
        )


class StockAdjustForm(forms.Form):
    """Signed stock adjustment — positive receives, negative issues."""

    delta = forms.IntegerField(
        label="Quantity change",
        help_text="Positive to receive stock, negative to issue stock.",
        widget=forms.NumberInput(
            attrs={
                "class": "field__input",
                "inputmode": "numeric",
                "placeholder": "e.g. 12 or -3",
            }
        ),
    )
    reason = forms.CharField(
        label="Reason",
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": "field__input",
                "autocomplete": "off",
                "placeholder": "e.g. Showroom issue / import receipt",
            }
        ),
    )

    def clean_delta(self):
        delta = self.cleaned_data["delta"]
        if delta == 0:
            raise forms.ValidationError(
                "Enter a non-zero change: positive to receive, negative to issue."
            )
        return delta