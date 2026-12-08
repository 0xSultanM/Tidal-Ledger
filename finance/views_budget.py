"""Budget CRUD screens (WP-2.2 — H3).

Spend is always computed by ``finance.services.budget_spent()``; this module
only lays out the budget-vs-actual rows and progress bars.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.models import Role
from core.mixins import role_required
from finance.forms import BudgetForm
from finance.models import Budget
from finance.services import budget_spent

ZERO = Decimal("0.00")
_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)


def _budget_rows():
    """Budget rows enriched with ``budget_spent()`` + progress metadata."""
    rows = []
    for budget in Budget.objects.all():
        spent = budget_spent(budget.pk)
        amount = budget.amount
        if amount > ZERO:
            percent = (spent / amount * Decimal("100")).quantize(Decimal("0.1"))
        else:
            percent = Decimal("100") if spent > ZERO else Decimal("0")
        rows.append(
            {
                "budget": budget,
                "spent": spent,
                "remaining": amount - spent,
                "percent": percent,
                "over_budget": spent > amount,
                "progress_max": amount if amount > ZERO else Decimal("1"),
            }
        )
    return rows


def _budget_context(form):
    rows = _budget_rows()
    total_amount = sum((row["budget"].amount for row in rows), ZERO)
    total_spent = sum((row["spent"] for row in rows), ZERO)
    return {
        "rows": rows,
        "form": form,
        "total_amount": total_amount,
        "total_spent": total_spent,
        "total_remaining": total_amount - total_spent,
        "overruns": sum(1 for row in rows if row["over_budget"]),
    }


@role_required(*_FINANCE_ROLES)
def budget_list(request):
    if request.method == "POST":
        form = BudgetForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Budget saved.")
            return redirect("finance:budget_list")
    else:
        form = BudgetForm()

    return render(
        request,
        "finance/budget_list.html",
        {"page_title": "Budgets", **_budget_context(form)},
    )


@role_required(*_FINANCE_ROLES)
def budget_edit(request, pk):
    budget = Budget.objects.filter(pk=pk).first()
    if budget is None:
        messages.error(request, "Budget not found.")
        return redirect("finance:budget_list")

    if request.method == "POST" and request.POST.get("action") == "delete":
        budget.delete()
        messages.success(request, "Budget deleted.")
        return redirect("finance:budget_list")

    if request.method == "POST":
        form = BudgetForm(request.POST, instance=budget)
        if form.is_valid():
            form.save()
            messages.success(request, "Budget updated.")
            return redirect("finance:budget_list")
    else:
        form = BudgetForm(instance=budget)

    return render(
        request,
        "finance/budget_edit.html",
        {"page_title": "Edit budget", "budget": budget, "form": form},
    )