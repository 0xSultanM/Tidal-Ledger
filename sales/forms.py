"""Sales pipeline forms (WP-3.2).

The create form is a plain ``ModelForm`` (a ``SalesOpportunity`` is a plain
row with no side effects on save — stage moves and invoicing go through
``sales.services``). The two small ``Form`` classes collect a stage move and a
follow-up note, keeping all validation server-side and the views thin.
"""

from datetime import timedelta

from django import forms
from django.utils import timezone

from sales.models import SalesOpportunity, SalesStage


class OpportunityForm(forms.ModelForm):
    """K3 "New deal" — customer, title, value, stage, expected close date."""

    class Meta:
        model = SalesOpportunity
        fields = ["customer", "title", "amount", "stage", "expected_close_date"]
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": "e.g. Annual LED panel restock"}
            ),
            "amount": forms.NumberInput(
                attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"}
            ),
            "stage": forms.Select,
            "expected_close_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = self.fields[
            "customer"
        ].queryset.filter(is_active=True)
        self.fields["customer"].empty_label = "Select a customer…"
        self.fields["stage"].initial = SalesStage.NEW_LEAD
        self.fields["expected_close_date"].initial = timezone.localdate() + timedelta(
            days=30
        )
        self.fields["amount"].help_text = "Expected deal value in BDT."


class StageMoveForm(forms.Form):
    """One dropdown value — the whole "Move →" interaction (no drag-and-drop)."""

    stage = forms.ChoiceField(
        label="Move to stage",
        choices=SalesStage.choices,
        widget=forms.Select,
    )


class FollowUpForm(forms.Form):
    """A follow-up note.

    The frozen schema has no note/thread model, so the note is shown back to
    the user as a toast and the deal's ``updated_at`` is bumped by
    ``sales.services.follow_up()``. The activity log on the detail page lists
    ``StageEvent`` rows because those are the only persisted history.
    """

    note = forms.CharField(
        label="Follow-up note",
        max_length=500,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Called the buyer, asked for a revised quote…",
            }
        ),
    )