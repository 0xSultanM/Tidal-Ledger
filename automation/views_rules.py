"""K10 — automation-rule list, CRUD, toggle and "Run now" (WP-3.10).

Page access is MANAGER + MARKETING (01 §5).  The views also carry
``@role_required`` so the new URL names are safe even before the orchestrator
registers them in ``core/gating.py``.

The engine lives in :mod:`automation.services_rules`: the form validates the
type-specific JSON with :func:`validate_rule`, and "Run now" calls
:func:`run_rule` and sends the user to the created job (or back to the list
with a toast when the rule produced no job).
"""

from __future__ import annotations

import json

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.shortcuts import redirect, render

from accounts.models import Role
from automation.models import AutomationRule, FestivalEvent
from automation.services_rules import (
    STATUS_ERROR,
    STATUS_INVALID,
    run_rule,
    validate_rule,
)
from core.mixins import role_required

RULE_ACCESS = (Role.MANAGER, Role.MARKETING)


# ---------------------------------------------------------------------------
# Form — type choice + raw JSON textarea, validated by validate_rule
# ---------------------------------------------------------------------------
class RuleForm(forms.Form):
    """Create/edit an ``AutomationRule`` without a bespoke form per type."""

    type = forms.ChoiceField(
        choices=AutomationRule.AutomationType.choices,
        label="Rule type",
        help_text="The JSON shape below must match the selected type.",
    )
    rule_text = forms.CharField(
        label="Rule JSON",
        widget=forms.Textarea(
            attrs={
                "rows": 12,
                "spellcheck": "false",
                "placeholder": '{\n  "festival_id": 1,\n  "channel": "EMAIL",\n'
                '  "subject": "Eid Mubarak — a gift for you",\n'
                '  "body_template": "Eid Mubarak, {name}! ..."\n}',
            }
        ),
        help_text="A JSON object; the shape depends on the rule type.",
    )
    is_active = forms.BooleanField(
        required=False,
        initial=True,
        label="Active",
        help_text="Inactive rules are skipped by the nightly pass and Run now.",
    )

    def clean(self):
        cleaned = super().clean()
        rule_type = cleaned.get("type")
        raw = (cleaned.get("rule_text") or "").strip()
        if not rule_type or not raw:
            return cleaned

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            self.add_error(
                "rule_text",
                f"Rule JSON is not valid JSON (line {exc.lineno}, "
                f"column {exc.colno}): {exc.msg}.",
            )
            return cleaned

        try:
            cleaned["rule"] = validate_rule(rule_type, payload)
        except ValidationError as exc:
            for message in exc.messages:
                self.add_error("rule_text", message)
        return cleaned


def _form_initial(rule: AutomationRule | None) -> dict:
    if rule is None:
        return {"is_active": True}
    return {
        "type": rule.type,
        "rule_text": json.dumps(rule.rule or {}, indent=2, ensure_ascii=False),
        "is_active": rule.is_active,
    }


def _save_rule(form: RuleForm, rule: AutomationRule | None):
    """Persist the validated payload, linking the festival FK when present."""
    cleaned = form.cleaned_data
    festival = None
    if cleaned["type"] == AutomationRule.AutomationType.FESTIVAL_OFFER:
        festival = FestivalEvent.objects.filter(
            pk=cleaned["rule"].get("festival_id")
        ).first()

    if rule is None:
        rule = AutomationRule()
    rule.type = cleaned["type"]
    rule.rule = cleaned["rule"]
    rule.is_active = cleaned["is_active"]
    rule.festival = festival
    rule.save()
    return rule


# ---------------------------------------------------------------------------
# K10 — list
# ---------------------------------------------------------------------------
@role_required(*RULE_ACCESS)
def rule_list(request):
    query = (request.GET.get("q") or "").strip()
    type_filter = (request.GET.get("type") or "").strip().upper()
    status_filter = (request.GET.get("status") or "").strip().lower()

    rules = AutomationRule.objects.select_related("festival", "campaign")
    if query:
        rules = rules.filter(
            Q(festival__name__icontains=query) | Q(type__icontains=query)
        )
    if type_filter in AutomationRule.AutomationType.values:
        rules = rules.filter(type=type_filter)
    else:
        type_filter = ""
    if status_filter == "active":
        rules = rules.filter(is_active=True)
    elif status_filter == "paused":
        rules = rules.filter(is_active=False)
    else:
        status_filter = ""

    counts = AutomationRule.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_active=True)),
    )

    return render(
        request,
        "automation/rule_list.html",
        {
            "page_title": "Automation rules",
            "rules": rules,
            "total_count": counts["total"],
            "active_count": counts["active"],
            "paused_count": counts["total"] - counts["active"],
            "query": query,
            "type_selected": type_filter,
            "status_selected": status_filter,
            "type_options": AutomationRule.AutomationType.choices,
            "has_filters": bool(query or type_filter or status_filter),
        },
    )


# ---------------------------------------------------------------------------
# K10 — create / edit
# ---------------------------------------------------------------------------
@role_required(*RULE_ACCESS)
def rule_create(request):
    if request.method == "POST":
        form = RuleForm(request.POST)
        if form.is_valid():
            rule = _save_rule(form, None)
            messages.success(
                request, f"Automation rule “{rule.get_type_display()}” created."
            )
            return redirect("automation:rule_list")
    else:
        form = RuleForm(initial=_form_initial(None))

    return render(
        request,
        "automation/rule_form.html",
        {
            "page_title": "New automation rule",
            "form": form,
            "rule": None,
            "is_edit": False,
        },
    )


@role_required(*RULE_ACCESS)
def rule_edit(request, pk):
    rule = AutomationRule.objects.filter(pk=pk).first()
    if rule is None:
        messages.error(request, "That automation rule no longer exists.")
        return redirect("automation:rule_list")

    if request.method == "POST":
        form = RuleForm(request.POST)
        if form.is_valid():
            rule = _save_rule(form, rule)
            messages.success(
                request, f"Automation rule “{rule.get_type_display()}” updated."
            )
            return redirect("automation:rule_list")
    else:
        form = RuleForm(initial=_form_initial(rule))

    return render(
        request,
        "automation/rule_form.html",
        {
            "page_title": f"Edit {rule.get_type_display()}",
            "form": form,
            "rule": rule,
            "is_edit": True,
        },
    )


# ---------------------------------------------------------------------------
# K10 — isActive toggle
# ---------------------------------------------------------------------------
@role_required(*RULE_ACCESS)
def rule_toggle(request, pk):
    rule = AutomationRule.objects.filter(pk=pk).first()
    if rule is None:
        messages.error(request, "That automation rule no longer exists.")
        return redirect("automation:rule_list")
    if request.method != "POST":
        return redirect("automation:rule_list")

    rule.is_active = not rule.is_active
    rule.save(update_fields=["is_active", "updated_at"])
    state = "activated" if rule.is_active else "paused"
    messages.success(request, f"Rule “{rule.get_type_display()}” {state}.")
    return redirect("automation:rule_list")


# ---------------------------------------------------------------------------
# K10 — "Run now"
# ---------------------------------------------------------------------------
@role_required(*RULE_ACCESS)
def rule_run(request, pk):
    rule = AutomationRule.objects.filter(pk=pk).first()
    if rule is None:
        messages.error(request, "That automation rule no longer exists.")
        return redirect("automation:rule_list")
    if request.method != "POST":
        return redirect("automation:rule_list")

    result = run_rule(rule, user=request.user)
    if result.job is not None:
        messages.success(request, result.detail)
        return redirect("automation:job_detail", pk=result.job.pk)

    if result.status in {STATUS_INVALID, STATUS_ERROR}:
        messages.error(request, result.detail)
    else:
        messages.info(request, result.detail or "The rule produced no job.")
    return redirect("automation:rule_list")