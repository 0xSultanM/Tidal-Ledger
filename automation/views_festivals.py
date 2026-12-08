"""K7 — festival calendar, FestivalEvent CRUD and suggest-campaign (WP-3.9).

Routes are fixed by 01 §6.8. Access is MANAGER + MARKETING, enforced with
``role_required`` here *and* centrally by ``core.gating`` (the orchestrator
registers the new URL names). ``festival_suggest_campaign`` is a thin redirect
into the campaign builder so both the calendar rows and the dashboard banner
share one prefill path.

The page renders the desktop month grid and the mobile agenda from the same
queryset; CSS (``.festival-calendar``) decides which is visible.
"""

from __future__ import annotations

import calendar

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from automation.models import FestivalEvent
from automation.services_festival import (
    countdown_days,
    countdown_label,
    upcoming,
)
from core.mixins import role_required

WEEKDAY_LABELS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")


class FestivalEventForm(forms.ModelForm):
    """Name/date/kind/greeting_tag/remind_before_days (01 §4.7)."""

    class Meta:
        model = FestivalEvent
        fields = [
            "name",
            "date",
            "kind",
            "greeting_tag",
            "remind_before_days",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Eid-ul-Fitr"}),
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "greeting_tag": forms.TextInput(
                attrs={"placeholder": 'e.g. "Eid Mubarak"'}
            ),
            "remind_before_days": forms.NumberInput(attrs={"min": 0, "max": 365}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].input_formats = ["%Y-%m-%d"]

    def clean_remind_before_days(self):
        days = self.cleaned_data["remind_before_days"]
        if days > 365:
            raise ValidationError("Keep the reminder within a year (0–365 days).")
        return days


def _decorate(events, today):
    """Attach countdown values used by the agenda and the dashboard-style rows."""
    for event in events:
        event.days_until = countdown_days(event, today=today)
        event.countdown = countdown_label(event, today=today)
    return events


def _month_grid(anchor, today):
    """Sunday-first month weeks, each day carrying its festival chips."""
    month_events = FestivalEvent.objects.filter(
        date__year=anchor.year, date__month=anchor.month
    ).order_by("date", "id")
    by_day = {}
    for event in month_events:
        by_day.setdefault(event.date, []).append(event)

    weeks = []
    for week in calendar.Calendar(firstweekday=6).monthdatescalendar(
        anchor.year, anchor.month
    ):
        days = []
        for day in week:
            days.append(
                {
                    "date": day,
                    "number": day.day,
                    "in_month": day.month == anchor.month,
                    "is_today": day == today,
                    "events": by_day.get(day, []),
                }
            )
        weeks.append(days)
    return weeks


@role_required(Role.MANAGER, Role.MARKETING)
def festival_list(request):
    today = timezone.localdate()
    events = _decorate(list(upcoming(days=None, today=today)), today)
    anchor = events[0].date if events else today

    return render(
        request,
        "automation/festival_list.html",
        {
            "page_title": "Festival calendar",
            "events": events,
            "event_count": len(events),
            "today": today,
            "month_label": anchor.strftime("%B %Y"),
            "month_anchor": anchor,
            "weekday_labels": WEEKDAY_LABELS,
            "weeks": _month_grid(anchor, today),
        },
    )


@role_required(Role.MANAGER, Role.MARKETING)
def festival_create(request):
    if request.method == "POST":
        form = FestivalEventForm(request.POST)
        if form.is_valid():
            event = form.save()
            messages.success(request, f"Festival “{event.name}” added.")
            return redirect("automation:festival_list")
    else:
        form = FestivalEventForm()

    return render(
        request,
        "automation/festival_form.html",
        {
            "page_title": "Add festival",
            "form": form,
            "is_edit": False,
        },
    )


@role_required(Role.MANAGER, Role.MARKETING)
def festival_edit(request, pk):
    event = FestivalEvent.objects.filter(pk=pk).first()
    if event is None:
        messages.error(request, "That festival no longer exists.")
        return redirect("automation:festival_list")

    if request.method == "POST":
        form = FestivalEventForm(request.POST, instance=event)
        if form.is_valid():
            event = form.save()
            messages.success(request, f"Festival “{event.name}” updated.")
            return redirect("automation:festival_list")
    else:
        form = FestivalEventForm(instance=event)

    return render(
        request,
        "automation/festival_form.html",
        {
            "page_title": f"Edit {event.name}",
            "form": form,
            "event": event,
            "is_edit": True,
        },
    )


@role_required(Role.MANAGER, Role.MARKETING)
def festival_delete(request, pk):
    event = FestivalEvent.objects.filter(pk=pk).first()
    if event is None:
        messages.error(request, "That festival no longer exists.")
        return redirect("automation:festival_list")

    if request.method == "POST":
        name = event.name
        event.delete()
        messages.success(request, f"Festival “{name}” removed.")
        return redirect("automation:festival_list")

    return render(
        request,
        "automation/festival_confirm_delete.html",
        {"page_title": f"Remove {event.name}", "event": event},
    )


@role_required(Role.MANAGER, Role.MARKETING)
def festival_suggest_campaign(request):
    """Redirect into the builder with ``?festival=<id>`` prefill."""
    raw = request.GET.get("festival") or ""
    event = (
        FestivalEvent.objects.filter(pk=int(raw)).first()
        if str(raw).isdigit()
        else None
    )
    if event is None:
        messages.error(request, "Pick a festival first.")
        return redirect("automation:festival_list")
    return redirect(f"{reverse('automation:campaign_create')}?festival={event.pk}")