"""Payroll + employee URLconf (WP-2.10, mounted at ``/finance/payroll/``).

Only the three employee screens add new named routes; process is the existing
W1 ``payroll_process`` name and the payslip is an anonymous internal path (its
view still enforces MANAGER/HR_FINANCE via ``role_required``).
"""

from django.urls import path

from . import views_payroll

urlpatterns = [
    path("", views_payroll.payroll_list, name="payroll_list"),
    path("employees/", views_payroll.employee_list, name="employee_list"),
    path("employees/new/", views_payroll.employee_create, name="employee_create"),
    path(
        "employees/<int:pk>/edit/",
        views_payroll.employee_edit,
        name="employee_edit",
    ),
    path("<int:pk>/process/", views_payroll.payroll_process, name="payroll_process"),
    path("<int:pk>/payslip/", views_payroll.payroll_payslip),
]