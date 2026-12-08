"""Employees + payroll screens (WP-2.10 — H1).

Thin views (03 §2.2):

* employee CRUD writes only the frozen ``Employee`` row;
* "Run payroll" bulk-creates one Draft ``PayrollRun`` per active employee for a
  month in a **single transaction**, skipping employees who already have a run
  for that period (the ``unique_together`` backstop must never surface as 500);
* processing/paid actions delegate to ``finance.services.process_payroll_run``
  and ``mark_payroll_paid`` — the only ledger write path;
* the payslip is a standalone print sheet (no app shell/nav), like invoices.

Routes: ``finance/urls_payroll.py``. Styles: ``static/css/apps/payroll.css``.
"""

from __future__ import annotations

import calendar
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import Role
from core.mixins import role_required
from finance.forms_payroll import EmployeeForm, PayrollPeriodForm
from finance.models import (
    Employee,
    FinanceType,
    PayrollRun,
    PayrollStatus,
)
from finance.services import mark_payroll_paid, process_payroll_run

ZERO = Decimal("0.00")
PAGE_SIZE = 30
_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _missing_run(request, pk):
    messages.error(request, f"Payroll run #{pk} no longer exists.")
    return redirect("finance:payroll_list")


def _month_stats(today=None):
    """This-month gross/net totals plus paid and pending counts (H1 cards)."""
    today = today or timezone.localdate()
    snapshot = PayrollRun.objects.filter(
        period_month=today.month, period_year=today.year
    ).aggregate(
        gross=Sum("gross"),
        deduction=Sum("deduction"),
        count=Count("id"),
        paid=Count("id", filter=Q(status=PayrollStatus.PAID)),
        pending=Count(
            "id",
            filter=Q(status__in=[PayrollStatus.DRAFT, PayrollStatus.PROCESSED]),
        ),
    )
    gross = snapshot["gross"] or ZERO
    deduction = snapshot["deduction"] or ZERO
    return {
        "month": today.month,
        "year": today.year,
        "month_label": calendar.month_name[today.month],
        "total_gross": gross,
        "total_net": gross - deduction,
        "run_count": snapshot["count"] or 0,
        "paid": snapshot["paid"] or 0,
        "pending": snapshot["pending"] or 0,
    }


@transaction.atomic
def _bulk_create_runs(month, year):
    """Create Draft runs for every active employee without one yet.

    One query to list employees, one to find existing employee ids, one
    ``bulk_create``. The whole thing runs inside a single transaction so a
    failure leaves no half-generated month behind. ``ignore_conflicts`` makes
    the ``unique_together`` race-safe: a concurrent insert is skipped rather
    than turning the request into a 500.
    """
    active = list(
        Employee.objects.filter(is_active=True).only("id", "basic_salary")
    )
    active_ids = [employee.pk for employee in active]
    existing = set(
        PayrollRun.objects.filter(
            period_month=month,
            period_year=year,
            employee_id__in=active_ids,
        ).values_list("employee_id", flat=True)
    )
    before = PayrollRun.objects.filter(
        period_month=month, period_year=year
    ).count()

    rows = [
        PayrollRun(
            employee=employee,
            period_month=month,
            period_year=year,
            gross=employee.basic_salary,
            deduction=ZERO,
            status=PayrollStatus.DRAFT,
        )
        for employee in active
        if employee.pk not in existing
    ]
    if rows:
        PayrollRun.objects.bulk_create(rows, ignore_conflicts=True)

    after = PayrollRun.objects.filter(
        period_month=month, period_year=year
    ).count()
    created = max(after - before, 0)
    skipped = max(len(active_ids) - created, 0)
    return created, skipped


def _runs_queryset(request):
    """Apply the status + employee filters to the runs table."""
    runs = PayrollRun.objects.select_related("employee")

    status = request.GET.get("status", "").strip().upper()
    if status in PayrollStatus.values:
        runs = runs.filter(status=status)
    else:
        status = ""

    query = request.GET.get("q", "").strip()
    if query:
        runs = runs.filter(
            Q(employee__name__icontains=query)
            | Q(employee__designation__icontains=query)
        )

    return runs, status, query


# ---------------------------------------------------------------------------
# H1 — Payroll grid
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def payroll_list(request):
    run_form = PayrollPeriodForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST":
        if request.POST.get("action") != "run_payroll":
            return redirect("finance:payroll_list")
        if run_form.is_valid():
            month = run_form.cleaned_data["month"]
            year = run_form.cleaned_data["year"]
            created, skipped = _bulk_create_runs(month, year)
            period = f"{calendar.month_name[month]} {year}"
            if created:
                note = f"Created {created} draft run{'s' if created != 1 else ''}"
                if skipped:
                    note += f"; skipped {skipped} existing"
                messages.success(request, f"{note} for {period}.")
                return redirect("finance:payroll_list")
            if skipped:
                run_form.add_error(
                    None,
                    f"All {skipped} active employee"
                    f"{'s' if skipped != 1 else ''} already have a payroll run "
                    f"for {period}. Nothing new was created.",
                )
            else:
                run_form.add_error(
                    None,
                    "No active employees to run payroll for. Add or reactivate "
                    "an employee first.",
                )
        else:
            messages.error(request, "Choose a valid payroll month and year.")

    runs, status, query = _runs_queryset(request)
    paginator = Paginator(runs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "finance/payroll/list.html",
        {
            "page_title": "Payroll",
            "stats": _month_stats(),
            "runs": page_obj.object_list,
            "page_obj": page_obj,
            "status": status,
            "query": query,
            "statuses": PayrollStatus.choices,
            "run_form": run_form,
            "querystring": _querystring_without_page(request),
        },
    )


# ---------------------------------------------------------------------------
# Employees — list / create / edit / deactivate
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def employee_list(request):
    employees = Employee.objects.all()

    state = request.GET.get("state", "").strip().lower()
    if state == "active":
        employees = employees.filter(is_active=True)
    elif state == "inactive":
        employees = employees.filter(is_active=False)
    else:
        state = ""

    query = request.GET.get("q", "").strip()
    if query:
        employees = employees.filter(
            Q(name__icontains=query)
            | Q(designation__icontains=query)
            | Q(phone__icontains=query)
            | Q(email__icontains=query)
        )

    counts = Employee.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_active=True)),
        inactive=Count("id", filter=Q(is_active=False)),
    )

    return render(
        request,
        "finance/payroll/employee_list.html",
        {
            "page_title": "Employees",
            "employees": employees,
            "state": state,
            "query": query,
            "counts": counts,
        },
    )


@role_required(*_FINANCE_ROLES)
def employee_create(request):
    if request.method == "POST":
        form = EmployeeForm(request.POST)
        if form.is_valid():
            employee = form.save()
            messages.success(request, f"Employee {employee.name} added.")
            return redirect("finance:employee_list")
    else:
        form = EmployeeForm()

    return render(
        request,
        "finance/payroll/employee_form.html",
        {
            "page_title": "New employee",
            "form": form,
            "employee": None,
        },
    )


@role_required(*_FINANCE_ROLES)
def employee_edit(request, pk):
    employee = Employee.objects.filter(pk=pk).first()
    if employee is None:
        messages.error(request, "That employee no longer exists.")
        return redirect("finance:employee_list")

    if request.method == "POST" and request.POST.get("action") in {
        "deactivate",
        "activate",
    }:
        activate = request.POST["action"] == "activate"
        employee.is_active = activate
        employee.save(update_fields=["is_active", "updated_at"])
        messages.success(
            request,
            f"{employee.name} {'reactivated' if activate else 'deactivated'}.",
        )
        return redirect("finance:employee_list")

    if request.method == "POST":
        form = EmployeeForm(request.POST, instance=employee)
        if form.is_valid():
            form.save()
            messages.success(request, f"Employee {employee.name} updated.")
            return redirect("finance:employee_list")
    else:
        form = EmployeeForm(instance=employee)

    return render(
        request,
        "finance/payroll/employee_form.html",
        {
            "page_title": f"Edit {employee.name}",
            "form": form,
            "employee": employee,
        },
    )


# ---------------------------------------------------------------------------
# Actions — process / mark paid / payslip
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def payroll_process(request, pk):
    """Process a Draft run (or mark a run paid) via the service layer.

    POST-only mutation; GET is a safe redirect so the route stays
    introspectable by the role-matrix harness. The service guards idempotency,
    so a repeated click never posts a second ``PAYROLL`` entry.
    """
    run = PayrollRun.objects.select_related("employee").filter(pk=pk).first()
    if run is None:
        return _missing_run(request, pk)
    if request.method != "POST":
        return redirect("finance:payroll_list")

    action = request.POST.get("action", "process")
    period = f"{run.period_month:02d}/{run.period_year}"
    try:
        if action == "mark_paid":
            mark_payroll_paid(run.pk, user=request.user)
            messages.success(
                request,
                f"{run.employee.name}'s {period} payroll marked paid.",
            )
        else:
            process_payroll_run(run.pk)
            messages.success(
                request,
                f"{run.employee.name}'s {period} payroll processed and posted "
                "to the ledger.",
            )
    except ValidationError as exc:
        detail = exc.messages[0] if exc.messages else "Payroll cannot be processed."
        messages.error(request, detail)
    return redirect("finance:payroll_list")


@role_required(*_FINANCE_ROLES)
def payroll_payslip(request, pk):
    """Standalone A4 payslip for one run (print HTML, not a PDF)."""
    run = PayrollRun.objects.select_related("employee").filter(pk=pk).first()
    if run is None:
        return _missing_run(request, pk)
    entry = (
        run.ledger_entries.filter(type=FinanceType.PAYROLL)
        .order_by("id")
        .first()
    )
    return render(
        request,
        "finance/payroll/payslip.html",
        {
            "page_title": f"Payslip {run.employee.name} "
            f"{run.period_month:02d}/{run.period_year}",
            "run": run,
            "employee": run.employee,
            "entry": entry,
        },
    )