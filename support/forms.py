"""Forms for the ticket workflow (WP-3.1 — S2/S3/S5).

Only the ticket feature forms live here; the portal's customer compose form
lands with WP-3.11. Every form is deliberately thin — legality of a status
transition and the assignee allow-list are decided by the views/services, not
by clever ``clean_*`` methods, so the rules stay in one place.
"""

from __future__ import annotations

from django import forms
from django.contrib.auth import get_user_model

from accounts.models import Role
from support.models import Customer, Ticket

User = get_user_model()


class TicketCreateForm(forms.ModelForm):
    """Staff creates a ticket on behalf of a customer (S3 / FR 3.2)."""

    class Meta:
        model = Ticket
        fields = ("customer", "title", "description", "source", "priority")
        widgets = {
            "description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "What did the customer report?",
                }
            ),
            "title": forms.TextInput(
                attrs={"placeholder": "Short summary of the issue"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.objects.filter(
            is_active=True
        ).order_by("name")
        # Logging a call should not fail just because the channel/priority was
        # not picked; the model defaults match the UI defaults.
        self.fields["source"].required = False
        self.fields["source"].initial = Ticket.TicketSource.PHONE
        self.fields["priority"].required = False
        self.fields["priority"].initial = Ticket.Priority.MEDIUM

    def clean(self):
        cleaned = super().clean()
        cleaned["source"] = cleaned.get("source") or Ticket.TicketSource.PHONE
        cleaned["priority"] = cleaned.get("priority") or Ticket.Priority.MEDIUM
        return cleaned


class TicketReplyForm(forms.Form):
    """A public reply or an internal note on a ticket thread."""

    body = forms.CharField(
        label="Reply",
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": "Write a reply to the customer…",
                "data-ticket-reply": "",
            }
        ),
    )
    is_internal_note = forms.BooleanField(
        label="Internal note (hidden from the customer)",
        required=False,
    )


class TicketStatusForm(forms.Form):
    """Validate the target status; transition legality is checked by the view."""

    status = forms.ChoiceField(choices=Ticket.TicketStatus.choices)


class TicketAssignForm(forms.Form):
    """Assignee choice, limited to active SUPPORT users.

    ``MANAGER`` may hand a ticket to any support agent; a support agent may
    only claim a ticket for themselves. The queryset is narrowed in
    ``__init__`` from the request user, so a manipulated POST cannot pick a
    non-SUPPORT user or (for SUPPORT) a colleague.
    """

    assignee = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        empty_label="Unassigned",
        label="Assignee",
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = User.objects.filter(
            role=Role.SUPPORT, is_active=True
        ).order_by("name", "email")
        if user is not None and not (
            getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")) == Role.MANAGER
        ):
            queryset = queryset.filter(pk=user.pk)
        self.fields["assignee"].queryset = queryset