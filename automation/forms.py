"""Campaign builder form (WP-3.7).

One ``ModelForm`` backs the four numbered cards. The audience fields are not
columns on ``Campaign`` — they are folded into the documented ``segment``
JSON shape on save. ``action`` is the submit button value: ``draft`` keeps the
campaign editable, ``schedule`` requires a timestamp and marks it SCHEDULED.
"""

from __future__ import annotations

from django import forms

from automation.models import Campaign
from automation.services_campaigns import clean_segment
from sales.models import SalesStage
from support.models import Customer

TRUTHY = {"1", "true", "on", "yes"}


def _area_choices():
    """Distinct customer areas, alphabetically, for the Audience select."""
    areas = (
        Customer.objects.exclude(area="")
        .values_list("area", flat=True)
        .distinct()
        .order_by("area")
    )
    return [("", "All areas")] + [(area, area) for area in areas]


class CampaignForm(forms.ModelForm):
    """Audience → Channel → Message → Schedule, saved as DRAFT or SCHEDULED."""

    loyal = forms.BooleanField(
        required=False,
        label="Loyal customers only",
        help_text="At least three won deals.",
    )
    area = forms.ChoiceField(
        required=False,
        label="Area",
        choices=(),
    )
    stage = forms.ChoiceField(
        required=False,
        label="Latest deal stage",
        choices=[("", "Any stage")] + list(SalesStage.choices),
    )

    class Meta:
        model = Campaign
        fields = [
            "name",
            "channel",
            "subject",
            "body_template",
            "scheduled_at",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={"placeholder": "e.g. Eid-ul-Adha loyal Dhaka"}
            ),
            "channel": forms.RadioSelect,
            "subject": forms.TextInput(
                attrs={"placeholder": "Eid Mubarak — a gift for you"}
            ),
            "body_template": forms.Textarea(
                attrs={
                    "rows": 6,
                    "placeholder": (
                        "Eid Mubarak, {name}! Visit us for the festive "
                        "collection."
                    ),
                }
            ),
            "scheduled_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.action = "draft"

        areas = _area_choices()
        current_area = ""
        if self.instance.pk:
            current_area = (self.instance.segment or {}).get("area", "")
        if current_area and current_area not in {value for value, _ in areas}:
            areas.append((current_area, current_area))
        self.fields["area"].choices = areas

        if self.instance.pk:
            segment = self.instance.segment or {}
            self.fields["loyal"].initial = bool(segment.get("loyal"))
            self.fields["area"].initial = segment.get("area", "")
            self.fields["stage"].initial = segment.get("stage", "")
        self.fields["scheduled_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]
        self.fields["channel"].help_text = (
            "Email, SMS, or both. SMS is 160 characters per segment."
        )

    # -- segment helpers --------------------------------------------------
    def _posted_segment(self):
        return clean_segment(
            loyal=str(self.data.get("loyal", "")).lower() in TRUTHY,
            area=self.data.get("area", ""),
            stage=self.data.get("stage", ""),
        )

    def current_segment(self):
        """The audience currently shown (posted data, else the instance)."""
        if self.is_bound:
            return self._posted_segment()
        if self.instance.pk:
            return self.instance.segment or {}
        return {}

    def clean(self):
        cleaned = super().clean()
        action = (self.data.get("action") or "draft").lower()
        if action not in {"draft", "schedule"}:
            self.add_error(None, "Choose Save draft or Save & schedule.")
            action = "draft"
        if action == "schedule" and not cleaned.get("scheduled_at"):
            self.add_error(
                "scheduled_at",
                "Pick a send time, or use a quick pick below.",
            )
        self.action = action
        return cleaned

    def save(self, commit=True):
        campaign = super().save(commit=False)
        campaign.segment = clean_segment(
            loyal=self.cleaned_data.get("loyal", False),
            area=self.cleaned_data.get("area", ""),
            stage=self.cleaned_data.get("stage", ""),
        )
        campaign.status = (
            Campaign.CampaignStatus.SCHEDULED
            if self.action == "schedule"
            else Campaign.CampaignStatus.DRAFT
        )
        if commit:
            campaign.save()
            self.save_m2m()
        return campaign