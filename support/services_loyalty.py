"""The one loyalty rule for CRM segments (FR 4.1, WP-3.6).

A customer is loyal when **either** condition holds:

* they have won at least ``LOYALTY_MIN_WON_DEALS`` deals (default 3), **or**
* their won-deal value totals at least ``LOYALTY_MIN_VALUE`` (default ৳50,000).

Both settings are read at call time, so tests and campaigns can override them
with ``django.test.override_settings`` without touching code.  There is
deliberately exactly one function here: the customer 360 header, the ranked
loyal list and (later) campaign segment previews all call :func:`is_loyal`
instead of growing their own copy of the rule.

The ``support.Customer.is_loyal`` model method is still an M1 placeholder that
returns ``False``; the frozen-schema rule for W11 forbids editing models, so
this service is the authoritative implementation.  A future additive wave can
make the model method delegate here.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Sum

#: Fallbacks used when settings do not define the thresholds (03 WP-3.6).
DEFAULT_MIN_WON_DEALS = 3
DEFAULT_MIN_VALUE = Decimal("50000.00")


def is_loyal(customer, min_won_deals=None, min_value=None):
    """Return ``True`` when ``customer`` passes either loyalty threshold.

    ``min_won_deals`` and ``min_value`` default to
    ``settings.LOYALTY_MIN_WON_DEALS`` / ``settings.LOYALTY_MIN_VALUE`` and
    then to the FR 4.1 defaults (3 deals / ৳50,000).

    The ranked list annotates ``won_deal_count`` and ``won_deal_value`` onto
    the customer queryset, so calling this function per row reuses those
    numbers instead of issuing an aggregate query per customer.  Without the
    annotations (e.g. on the 360 page) it performs one count + one sum in a
    single aggregate query.
    """
    if min_won_deals is None:
        min_won_deals = getattr(
            settings, "LOYALTY_MIN_WON_DEALS", DEFAULT_MIN_WON_DEALS
        )
    if min_value is None:
        min_value = getattr(settings, "LOYALTY_MIN_VALUE", DEFAULT_MIN_VALUE)

    min_won_deals = int(min_won_deals)
    min_value = Decimal(str(min_value))

    won_deals = getattr(customer, "won_deal_count", None)
    won_value = getattr(customer, "won_deal_value", None)
    if won_deals is None or won_value is None:
        stats = customer.opportunities.filter(stage="WON").aggregate(
            won_deal_count=Count("pk"),
            won_deal_value=Sum("amount"),
        )
        won_deals = stats["won_deal_count"] or 0
        won_value = stats["won_deal_value"] or Decimal("0.00")

    return won_deals >= min_won_deals or Decimal(won_value) >= min_value