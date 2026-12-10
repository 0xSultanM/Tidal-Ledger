"""Seed the deterministic Bangladesh B2B demo dataset.

Implements planning/04-demo-data-spec.md §3 (volumes) and §7 (load order /
golden DB) for WP-5.4.  Everything is generated from one
``random.Random(20260347)`` instance and one fixed "today" anchor
(``2027-02-17``): no wall clock, locale or UUID randomness is used anywhere.

Scales
------
``--scale minimal``
    Fast test scale (240 rows) used by the Django test-suite and
    ``scripts/verify.sh``.  It must finish in well under ten seconds.
``--scale demo``
    Presentation scale (1 488 rows) used for the ten-minute demo and for the
    committed golden database ``data/demo/db.sqlite3``.  It must finish in
    under sixty seconds.

``--reset`` deletes the rows this command owns and rebuilds them.  Without
``--reset`` the reference rows are upserted and the generated volume is only
created when it is absent (a second invocation is a no-op).  ``--dry-run``
never touches the ORM: it prints the same plan the real run will execute.

Schema limits reported by this lane
-----------------------------------
``inventory.StockItem`` has no ``unit_cost``/``price`` column (schema frozen),
so the Manager dashboard's "stock value" KPI is hard-coded to zero by
``dashboard.services.summary``.  The seed therefore cannot make that one tile
non-zero; catalogue prices live on supply-order and invoice lines instead.
"""

from __future__ import annotations

import json
import random
import time
from calendar import monthrange
from datetime import date, datetime, time as dt_time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

#: The one and only seed (planning/04-demo-data-spec.md §1.1).
SEED = 20260347

#: The seed's only notion of "today" (planning/04-demo-data-spec.md §1.2).
SEED_ANCHOR = date(2027, 2, 17)

SPEC_PATH = "planning/04-demo-data-spec.md"

#: Demo password for every seeded user (documented in README).
DEMO_PASSWORD = "Demo12345!"

PAISE = Decimal("0.01")
ZERO = Decimal("0.00")

TZ = ZoneInfo("Asia/Dhaka")

LOC_DCW = "Dhaka Central Warehouse"
LOC_CBW = "CTG Bond Warehouse"
LOC_SD = "Sylhet Depot"

FIXTURES = (
    ("accounts", "users.json"),
    ("support", "customers_small.json"),
    ("automation", "festivals.json"),
)

#: (section label, ((model, minimal rows, demo rows, optional?), ...)).
#: Kept as static constants so the plan prints before any model import. Values
#: are in lock-step with planning/04-demo-data-spec.md §3 (User is 14 at demo:
#: the 8 demo staff, 5 customer logins and the ``marketing1`` CSV-owner alias).
PLAN = (
    (
        "reference",
        (
            ("accounts.User", 5, 14, False),
            ("support.Customer", 6, 30, False),
            ("inventory.StockItem", 12, 50, False),
            ("supplychain.Supplier", 4, 10, False),
            ("finance.Employee", 4, 12, False),
            ("automation.FestivalEvent", 8, 14, False),
        ),
    ),
    (
        "ERP",
        (
            ("supplychain.SupplyOrder", 6, 40, False),
            ("supplychain.SupplyOrderItem", 18, 120, False),
            ("inventory.StockMovement", 24, 120, True),
            ("finance.LedgerEntry", 25, 220, False),
            ("finance.Payable", 4, 30, False),
            ("finance.Receivable", 6, 45, False),
            ("finance.Invoice", 8, 60, False),
            ("finance.InvoiceLine", 16, 120, False),
            ("finance.PayrollRun", 8, 48, False),
            ("finance.Budget", 3, 12, True),
        ),
    ),
    (
        "CRM",
        (
            ("support.Ticket", 10, 100, False),
            ("support.TicketMessage", 26, 260, False),
            ("sales.SalesOpportunity", 10, 55, False),
            ("sales.StageEvent", 8, 40, True),
        ),
    ),
    (
        "automation",
        (
            ("automation.Campaign", 3, 12, False),
            ("automation.NotificationJob", 2, 12, False),
            ("automation.AutomationRule", 4, 4, False),
            ("automation.RecipientLog", 20, 60, True),
        ),
    ),
)

SCALE_INDEX = {"minimal": 1, "demo": 2}

# ---------------------------------------------------------------------------
# Reference catalogues (planning/04-demo-data-spec.md §2, §4, §5)
# ---------------------------------------------------------------------------

#: Staff roster.  The first four are the WP-1.9 fixture logins used by the e2e
#: suite (``manager@``, ``hr@``, ``support@``, ``marketing@``).  The remaining
#: rows complete the two-per-role demo roster; ``marketing1@…bd`` also resolves
#: the ``owner`` column in ``data/csv/pipeline.csv``.
EXTRA_STAFF = (
    ("rezaul@b2bdemo.com", "Rezaul Karim", "+8801711001105", "MANAGER", True),
    ("finance@b2bdemo.com", "Sharmin Chowdhury", "+8801711001106", "HR_FINANCE", False),
    ("support2@b2bdemo.com", "Mitu Barua", "+8801711001107", "SUPPORT", False),
    (
        "marketing1@b2bdemo.com.bd",
        "Sadia Islam",
        "+8801711001108",
        "MARKETING",
        False,
    ),
    (
        "marketing2@b2bdemo.com.bd",
        "Arif Mahmud",
        "+8801711001109",
        "MARKETING",
        False,
    ),
)

#: Customer logins (planning/04-demo-data-spec.md §2.2).  ``customer`` is
#: back-filled by e-mail after the support phase creates the Customer rows.
CUSTOMER_LOGINS = (
    ("karim@ctgsteelmart.com.bd", "Abdul Karim", "+8801812345613"),
    ("golam@sylhethardware.com.bd", "Golam Kibria", "+8801812345620"),
    ("habib@khulnatrading.bd", "Habibur Rahman", "+8801812345624"),
    ("aziz@rajshahidist.bd", "Azizur Rahman", "+8801812345628"),
)

#: (name, company, email, phone, area, since, notes, loyal)
CUSTOMERS = (
    ("Md. Rafiqul Islam", "Rahman Traders", "rafiq@rahmantraders.com.bd", "+8801812345601", "Dhaka", "2019-03-12", "Long-standing hardware retailer; orders monthly.", True),
    ("Nusrat Jahan", "Nusrat Fashion House", "nusrat@nusratfashion.bd", "+8801812345602", "Dhaka", "2021-07-05", "Boutique chain; buys printed cotton and georgette.", False),
    ("Shahidul Alam", "Alam Electronics & Lighting", "shahid@alamelectronics.com.bd", "+8801812345603", "Dhaka", "2018-01-22", "Buys LED panels and drivers in bulk; credit terms 30 days.", True),
    ("Farhana Akter", "Farhana Boutique", "farhana@farhanaboutique.bd", "+8801812345604", "Dhaka", "2022-09-14", "Small boutique; seasonal fabric buyer.", False),
    ("Kamrul Hasan", "Hasan Hardware Mart", "kamrul@hasanhardware.com.bd", "+8801812345605", "Dhaka", "2017-05-30", "Hardware retailer; monthly restock.", False),
    ("Taslima Begum", "Taslima Home Kitchen", "taslima@taslimahome.bd", "+8801812345606", "Dhaka", "2020-11-08", "Home kitchen retailer; prefers WhatsApp.", False),
    ("Imran Chowdhury", "Chowdhury Distribution Ltd", "imran@chowdhurydist.com.bd", "+8801812345607", "Dhaka", "2016-08-19", "Large distributor; credit terms 30 days.", True),
    ("Rina Sultana", "Rina Cosmetics Corner", "rina@rinacosmetics.bd", "+8801812345608", "Dhaka", "2023-02-11", "Cosmetics counter in Dhaka.", False),
    ("Anwar Hossain", "Anwar Steel & Fittings", "anwar@anwarsteel.com.bd", "+8801812345609", "Dhaka", "2015-12-03", "Steel and fittings buyer; bulk orders.", False),
    ("Salma Khatun", "Salma General Store", "salma@salmastore.bd", "+8801812345610", "Dhaka", "2021-04-27", "Neighbourhood general store.", False),
    ("Mizanur Rahman", "Mizan Packaging Supplies", "mizan@mizanpack.com.bd", "+8801812345611", "Dhaka", "2019-10-16", "Packaging supplier to garment factories.", False),
    ("Jannatul Ferdous", "Jannat Fabrics", "jannat@jannatfabrics.bd", "+8801812345612", "Dhaka", "2022-06-01", "Bulk fabric buyer.", False),
    ("Abdul Karim", "Chattogram Steel Mart", "karim@ctgsteelmart.com.bd", "+8801812345613", "Chattogram", "2018-11-20", "LED and fittings distributor for Chattogram.", True),
    ("Rubel Das", "Rubel Lighting House", "rubel@rubellighting.com.bd", "+8801812345614", "Chattogram", "2020-03-09", "Seasonal buyer of lighting and electrical fittings.", False),
    ("Nazma Akter", "Nazma Textile Depot", "nazma@nazmatextile.bd", "+8801812345615", "Chattogram", "2017-09-25", "Textile depot; buys woven fabric.", False),
    ("Faisal Mahmud", "Faisal Frozen Foods", "faisal@faisalfrozen.bd", "+8801812345616", "Chattogram", "2021-01-18", "Frozen food trader; cold-chain buyer.", False),
    ("Sheuli Rani Das", "Sheuli Home Decor", "sheuli@sheulidecor.bd", "+8801812345617", "Chattogram", "2023-05-07", "Home decor retailer.", False),
    ("Belal Uddin", "Belal Traders", "belal@belaltraders.com.bd", "+8801812345618", "Chattogram", "2016-07-12", "General trading house.", False),
    ("Marium Chowdhury", "Marium Kitchenware", "marium@mariumkitchen.bd", "+8801812345619", "Chattogram", "2022-12-02", "Kitchenware retailer.", False),
    ("Golam Kibria", "Sylhet Hardware House", "golam@sylhethardware.com.bd", "+8801812345620", "Sylhet", "2019-06-14", "Needs delivery to project site; prefers WhatsApp.", True),
    ("Runa Laila", "Runa Fashion Point", "runa@runafashion.bd", "+8801812345621", "Sylhet", "2021-08-23", "Fashion retailer; seasonal buyer.", False),
    ("Shafiq Ahmed", "Shafiq Enterprise", "shafiq@shafiqenterprise.bd", "+8801812345622", "Sylhet", "2018-04-06", "Enterprise buyer; credit terms 30 days.", False),
    ("Priya Sen", "Priya Home & Living", "priya@priyahome.bd", "+8801812345623", "Sylhet", "2023-03-19", "Home and living store.", False),
    ("Habibur Rahman", "Khulna Trading Co.", "habib@khulnatrading.bd", "+8801812345624", "Khulna", "2017-02-28", "Seasonal buyer; monthly restock of household goods.", False),
    ("Sharmin Sultana", "Sharmin Cosmetics", "sharmin@sharmincosmetics.bd", "+8801812345625", "Khulna", "2022-10-10", "Bulk fabric buyer; also stocks cosmetic gift sets.", False),
    ("Delwar Hossain", "Delwar Electricals", "delwar@delwarelectricals.bd", "+8801812345626", "Khulna", "2019-12-15", "Electricals retailer.", False),
    ("Nasrin Akter", "Nasrin Variety Store", "nasrin@nasrinvariety.bd", "+8801812345627", "Khulna", "2020-05-21", "Variety store; small frequent orders.", False),
    ("Azizur Rahman", "Rajshahi Distributors", "aziz@rajshahidist.bd", "+8801812345628", "Rajshahi", "2016-11-11", "Regional distributor; credit terms 30 days.", True),
    ("Sabina Yasmin", "Sabina Textiles", "sabina@sabinatextiles.bd", "+8801812345629", "Rajshahi", "2021-03-04", "Buys woven and printed fabric quarterly.", False),
    ("Mahfuz Alam", "Mahfuz Packaging", "mahfuz@mahfuzpack.bd", "+8801812345630", "Rajshahi", "2023-07-27", "Packaging buyer; growing account.", False),
)

#: (name, contact, phone, email, country, kind)
SUPPLIERS = (
    ("Shenzhen Guanghua Electronics Co.", "Li Wei", "+8675588001200", "sales@guanghua-elec.cn", "China", "INTERNATIONAL"),
    ("Ningbo Yijia Hardware", "Chen Hao", "+8657487713300", "export@ningboyijia.cn", "China", "INTERNATIONAL"),
    ("Guangzhou Textile Group", "Zhou Min", "+8620838812000", "trade@gztextilegroup.cn", "China", "INTERNATIONAL"),
    ("Busan Marine Foods Co.", "Park Ji-hoon", "+82517402200", "export@busanmarine.kr", "South Korea", "INTERNATIONAL"),
    ("Seoul Cosmetics Lab", "Kim Seo-yeon", "+82327205500", "b2b@seoulcosmetics.kr", "South Korea", "INTERNATIONAL"),
    ("Dongguan PolyPack", "Liu Fang", "+8676988221100", "sales@dgpolypack.cn", "China", "INTERNATIONAL"),
    ("Karim Bhai Electronics", "Md. Karim Mia", "+8801711223344", "karim@karimbhaielectronics.bd", "Bangladesh", "LOCAL_VENDOR"),
    ("Shanti Textiles Ltd", "Md. Shahidul Islam", "+8801711234567", "sales@shantitextiles.com.bd", "Bangladesh", "LOCAL_VENDOR"),
    ("Chattogram Trading House", "Nurul Absar", "+8801811556677", "info@ctgtradinghouse.bd", "Bangladesh", "LOCAL_VENDOR"),
    ("Rupganj Packaging", "Abdul Barek", "+8801911667788", "orders@rupganjpack.bd", "Bangladesh", "LOCAL_VENDOR"),
)

#: (sku, name, unit, reorder, location, supplier name, catalogue price)
STOCK = (
    ("EG-001", "LED Panel Light 40W", "pcs", 40, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 1150),
    ("EG-002", "LED Panel Light 24W", "pcs", 40, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 780),
    ("EG-003", "LED Bulb 12W", "pcs", 100, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 180),
    ("EG-004", "LED Driver 40W", "pcs", 50, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 420),
    ("EG-005", "LED Driver 24W", "pcs", 50, LOC_CBW, "Shenzhen Guanghua Electronics Co.", 310),
    ("EG-006", "LED Floodlight 100W", "pcs", 25, LOC_CBW, "Shenzhen Guanghua Electronics Co.", 2650),
    ("EG-007", "LED Street Light 60W", "pcs", 20, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 3900),
    ("EG-008", "MCB Distribution Board 8-Way", "pcs", 30, LOC_DCW, "Karim Bhai Electronics", 1450),
    ("EG-009", "MCB Distribution Board 12-Way", "pcs", 25, LOC_CBW, "Karim Bhai Electronics", 2100),
    ("EG-010", "MCB 32A Single Pole", "pcs", 120, LOC_DCW, "Karim Bhai Electronics", 240),
    ("EG-011", "Copper Wire 2.5mm (100m coil)", "coil", 35, LOC_DCW, "Ningbo Yijia Hardware", 4650),
    ("EG-012", "Copper Wire 1.5mm (100m coil)", "coil", 40, LOC_CBW, "Ningbo Yijia Hardware", 2950),
    ("EG-013", "PVC Conduit Pipe 20mm (3m)", "pcs", 200, LOC_DCW, "Ningbo Yijia Hardware", 95),
    ("EG-014", "PVC Junction Box", "pcs", 150, LOC_SD, "Ningbo Yijia Hardware", 65),
    ("EG-015", "Digital Signage Stand 55 inch", "pcs", 10, LOC_DCW, "Shenzhen Guanghua Electronics Co.", 12500),
    ("EG-016", "Digital Signage Stand 43 inch", "pcs", 12, LOC_CBW, "Shenzhen Guanghua Electronics Co.", 8900),
    ("EG-017", "Smart Wi-Fi Switch 2-Gang", "pcs", 60, LOC_DCW, "Karim Bhai Electronics", 1350),
    ("EG-018", "IPS Battery 100Ah", "pcs", 15, LOC_CBW, "Shenzhen Guanghua Electronics Co.", 18500),
    ("TX-001", "Woven Cotton Fabric 60 inch", "metre", 150, LOC_DCW, "Guangzhou Textile Group", 210),
    ("TX-002", "Printed Cotton Fabric 44 inch", "metre", 150, LOC_DCW, "Guangzhou Textile Group", 245),
    ("TX-003", "Denim Fabric 12oz", "metre", 120, LOC_DCW, "Guangzhou Textile Group", 390),
    ("TX-004", "Polyester Yarn 150D", "kg", 200, LOC_DCW, "Guangzhou Textile Group", 185),
    ("TX-005", "Cotton Yarn 30s", "kg", 200, LOC_DCW, "Shanti Textiles Ltd", 165),
    ("TX-006", "Viscose Fabric", "metre", 100, LOC_CBW, "Guangzhou Textile Group", 275),
    ("TX-007", "Georgette Fabric", "metre", 100, LOC_DCW, "Guangzhou Textile Group", 230),
    ("TX-008", "Muslin Fabric", "metre", 80, LOC_DCW, "Shanti Textiles Ltd", 195),
    ("TX-009", "Lining Fabric", "metre", 100, LOC_CBW, "Shanti Textiles Ltd", 120),
    ("TX-010", "Interlining Fabric", "metre", 90, LOC_DCW, "Shanti Textiles Ltd", 110),
    ("TX-011", "Cotton Thread Spool 5000m", "spool", 150, LOC_DCW, "Shanti Textiles Ltd", 95),
    ("TX-012", "Garment Button Set (gross)", "gross", 60, LOC_DCW, "Shanti Textiles Ltd", 240),
    ("TX-013", "Zipper 20cm (100 pcs)", "pack", 50, LOC_CBW, "Shanti Textiles Ltd", 380),
    ("TX-014", "Woven Label Roll (1000 pcs)", "roll", 40, LOC_DCW, "Rupganj Packaging", 650),
    ("HM-001", "Stainless Steel Pressure Cooker 5L", "pcs", 20, LOC_SD, "Chattogram Trading House", 2850),
    ("HM-002", "Non-Stick Frying Pan 28cm", "pcs", 30, LOC_DCW, "Ningbo Yijia Hardware", 1350),
    ("HM-003", "Melamine Dinner Set 32-pc", "set", 25, LOC_SD, "Ningbo Yijia Hardware", 2250),
    ("HM-004", "Stainless Steel Tiffin Carrier 4-Tier", "pcs", 40, LOC_DCW, "Chattogram Trading House", 980),
    ("HM-005", "Ceramic Tea Set 15-pc", "set", 20, LOC_SD, "Ningbo Yijia Hardware", 1750),
    ("HM-006", "Kitchen Knife Set 5-pc", "set", 35, LOC_DCW, "Ningbo Yijia Hardware", 1250),
    ("HM-007", "Cosmetic Gift Set — Skincare 5-pc", "set", 25, LOC_DCW, "Seoul Cosmetics Lab", 2450),
    ("HM-008", "Face Wash 100ml (pack of 12)", "pack", 40, LOC_DCW, "Seoul Cosmetics Lab", 1680),
    ("HM-009", "Body Lotion 200ml (pack of 12)", "pack", 40, LOC_CBW, "Seoul Cosmetics Lab", 2160),
    ("HM-010", "Lipstick Assortment (24 pcs)", "box", 30, LOC_DCW, "Seoul Cosmetics Lab", 3600),
    ("HM-011", "Corrugated Carton 5-Ply (25)", "bundle", 60, LOC_DCW, "Dongguan PolyPack", 1450),
    ("HM-012", "Corrugated Carton 3-Ply (25)", "bundle", 80, LOC_DCW, "Dongguan PolyPack", 980),
    ("HM-013", "PET Jar 500ml (100)", "pack", 50, LOC_DCW, "Rupganj Packaging", 1650),
    ("HM-014", "PET Jar 250ml (100)", "pack", 50, LOC_CBW, "Rupganj Packaging", 1100),
    ("HM-015", "Frozen Hilsa Fish 1kg", "kg", 40, LOC_CBW, "Busan Marine Foods Co.", 1450),
    ("HM-016", "Frozen Rohu Fish 1kg", "kg", 40, LOC_CBW, "Busan Marine Foods Co.", 620),
    ("HM-017", "Frozen Shrimp 500g", "pack", 30, LOC_CBW, "Busan Marine Foods Co.", 890),
    ("HM-018", "Steel Almirah 4-Shelf", "pcs", 10, LOC_DCW, "Chattogram Trading House", 16500),
)

OUT_OF_STOCK = {"EG-005", "TX-003", "HM-001", "HM-009", "HM-015"}
LOW_STOCK = {
    "EG-007", "EG-010", "EG-012", "EG-016", "TX-001", "TX-006", "TX-009",
    "TX-014", "HM-002", "HM-007", "HM-012", "HM-018",
}
MINIMAL_SKUS = {
    "EG-001", "EG-002", "EG-003", "EG-004", "EG-007", "EG-008", "EG-009",
    "EG-010", "TX-001", "TX-003", "TX-005", "TX-008",
}
MINIMAL_SUPPLIERS = {
    "Shenzhen Guanghua Electronics Co.",
    "Guangzhou Textile Group",
    "Karim Bhai Electronics",
    "Shanti Textiles Ltd",
}
MINIMAL_CUSTOMERS = {
    "rafiq@rahmantraders.com.bd",
    "shahid@alamelectronics.com.bd",
    "karim@ctgsteelmart.com.bd",
    "golam@sylhethardware.com.bd",
    "habib@khulnatrading.bd",
    "aziz@rajshahidist.bd",
}
MINIMAL_EMPLOYEES = {
    "Md. Jasim Uddin",
    "Shahin Alam",
    "Rakibul Islam",
    "Tanjila Rahman",
}
MINIMAL_FESTIVALS = {
    "Victory Day",
    "Ramadan Start",
    "Pohela Falgun",
    "International Mother Language Day (Shaheed Day)",
    "Eid-ul-Fitr",
    "Pohela Boishakh (1434)",
    "Eid-ul-Adha",
    "Durga Puja (Bijoya Dashami)",
}

#: (name, designation, phone, email, basic, joined_on)
EMPLOYEES = (
    ("Md. Jasim Uddin", "Accounts Officer", "+8801611002201", "jasim@b2bdemo.com.bd", 42000, "2021-02-01"),
    ("Farzana Yesmin", "Senior Accountant", "+8801611002202", "farzana@b2bdemo.com.bd", 56000, "2019-07-15"),
    ("Shahin Alam", "Warehouse In-charge (Dhaka)", "+8801611002203", "shahin@b2bdemo.com.bd", 38000, "2020-09-01"),
    ("Nazmul Hossain", "Warehouse In-charge (Chattogram)", "+8801611002204", "nazmul@b2bdemo.com.bd", 36000, "2022-01-10"),
    ("Rakibul Islam", "Sales Officer", "+8801611002205", "rakib@b2bdemo.com.bd", 45000, "2021-11-20"),
    ("Sumaiya Akter", "Sales Officer", "+8801611002206", "sumaiya@b2bdemo.com.bd", 45000, "2023-03-06"),
    ("Tanjila Rahman", "Support Executive", "+8801611002207", "tanjila@b2bdemo.com.bd", 32000, "2022-08-14"),
    ("Sabbir Ahmed", "Support Executive", "+8801611002208", "sabbir@b2bdemo.com.bd", 30000, "2023-05-22"),
    ("Abdul Malek", "Field Delivery Man", "+8801611002209", "malek@b2bdemo.com.bd", 24000, "2018-06-03"),
    ("Rashed Mia", "Field Delivery Man", "+8801611002210", "rashed@b2bdemo.com.bd", 22000, "2019-09-17"),
    ("Nusrat Parvin", "HR & Admin Manager", "+8801611002211", "parvin@b2bdemo.com.bd", 85000, "2017-04-11"),
    ("Mokbul Hossain", "Office Assistant", "+8801611002212", "mokbul@b2bdemo.com.bd", 22000, "2020-12-01"),
)

TICKET_BODIES = (
    "Assalamu alaikum, our last order of LED drivers ({reference}) is still at customs — when will it arrive?",
    "Bhai, 2 boxes damaged in the last delivery, need replacement urgently.",
    "Price list please for cotton fabric, we need 500 metres this month.",
    "Payment done yesterday via bKash, please check and update our ledger.",
    "The MCB boards you sent are 8-way, we ordered 12-way. Please advise.",
    "Can you deliver to our Sylhet outlet by Thursday? Customer pickup is Friday.",
    "Messenger: Is the 55 inch signage stand available in stock? Need 4 units.",
    "URGENT — the frozen fish consignment temperature log shows a break. Call me.",
)
TICKET_TITLES = (
    "Customs status for LED driver shipment",
    "Damaged cartons in last delivery",
    "Cotton fabric price list request",
    "bKash payment not reflected in ledger",
    "Wrong MCB board model delivered",
    "Delivery needed before Friday pickup",
    "Signage stand stock availability",
    "URGENT: frozen fish temperature break",
    "Invoice copy request for February",
    "Bulk order enquiry — melamine dinner sets",
    "Replacement request for damaged LED panels",
    "Credit terms application for new outlet",
    "Delivery timing for Chattogram order",
    "Warranty claim for IPS battery",
    "Stock availability — PET jars",
    "Payment schedule for outstanding invoice",
    "Wrong colour fabric delivered",
    "Request for proforma invoice",
    "Weekend delivery coordination",
    "Urgent: consignment held at customs",
)
REPLY_BODIES = (
    "Assalamu alaikum. We have checked with the warehouse and the consignment is expected at the Dhaka hub tomorrow. We will call you before dispatch.\n\n— Sohel, Support",
    "Thank you for flagging this. Please send a photo of the damaged cartons; we are raising a replacement note with the supplier today.\n\n— Farzana, Support",
    "Our current price list for cotton fabric is attached. For 500 metres we can hold the quoted rate for seven days.\n\n— Sohel, Support",
    "We have verified the bKash transaction and updated your ledger. A receipt copy is on its way to your email.\n\n— Farzana, Support",
    "Apologies for the mix-up. We will collect the 8-way boards and deliver the 12-way units by Thursday.\n\n— Sohel, Support",
    "Delivery to Sylhet is scheduled for Thursday morning; the driver will call one hour ahead.\n\n— Farzana, Support",
    "The 55 inch signage stand is in stock at the Dhaka warehouse. We can reserve four units for 48 hours.\n\n— Sohel, Support",
    "We have escalated this to the cold-chain team and will share the temperature log with you today.\n\n— Farzana, Support",
)
LOST_REASONS = (
    "Lost on price — competitor quoted 8% lower",
    "Delivery timeline too long for customer",
    "Budget deferred to next quarter",
    "Customer chose an existing supplier",
    "Specification mismatch on fabric width",
)
CAMPAIGN_SUBJECTS = (
    "A special offer for {company}",
    "New stock just landed at our Dhaka warehouse",
    "Eid greetings from our team",
    "Your monthly restock, ready to dispatch",
)
CAMPAIGN_BODIES = (
    "Dear {name}, as a valued partner we have reserved stock for {company}. "
    "Reply to this message and our sales desk will confirm quantities and pricing.",
    "Dear {name}, fresh stock has arrived and is moving fast. "
    "Order before the weekend to lock in this month's rate for {company}.",
    "Dear {name}, warm greetings from all of us. "
    "May the season bring prosperity to {company} and your family.",
)

#: Fixed phrase used by the mock worker for one edge-case failure row.
JOB_ERROR = "SMTP 550 mailbox unavailable for recipient domain"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _money(value) -> Decimal:
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def _fixture_path(app_label: str, filename: str) -> Path:
    return Path(settings.BASE_DIR) / app_label / "fixtures" / filename


def _fixture_fields(app_label: str, filename: str) -> list[dict]:
    """Return the ``fields`` dicts of a standard Django JSON fixture."""
    with _fixture_path(app_label, filename).open(encoding="utf-8") as handle:
        entries = json.load(handle)
    if not isinstance(entries, list):
        raise ValueError(f"{app_label}/fixtures/{filename} must be a JSON list")
    return [entry["fields"] for entry in entries]


def _at(day: date, hour: int = 9, minute: int = 0) -> datetime:
    """Aware datetime on ``day`` in Asia/Dhaka (stored as UTC by Django)."""
    naive = datetime.combine(day, dt_time(hour=hour, minute=minute))
    return timezone.make_aware(naive, TZ)


def _month_iter(start: date, count: int):
    """Yield the first day of ``count`` consecutive months from ``start``."""
    year, month = start.year, start.month
    for _ in range(count):
        yield date(year, month, 1)
        month += 1
        if month == 13:
            year, month = year + 1, 1


def _month_end(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


# ---------------------------------------------------------------------------
# Seeder
# ---------------------------------------------------------------------------
class _Seeder:
    """One deterministic run of the demo dataset."""

    def __init__(self, scale: str, rng: random.Random, stdout):
        self.scale = scale
        self.demo = scale == "demo"
        self.rng = rng
        self.stdout = stdout

        self.support_users: list = []
        self.marketing_users: list = []
        self.finance_users: list = []
        self.manager_users: list = []
        self.customer_login_users: list = []

    # -- reference phases ---------------------------------------------------
    def seed_accounts(self):
        from accounts.models import User

        fixture_users = _fixture_fields("accounts", "users.json")
        rows = list(fixture_users)
        if self.demo:
            for email, name, phone, role, is_staff in EXTRA_STAFF:
                rows.append(
                    {
                        "email": email,
                        "name": name,
                        "phone": phone,
                        "role": role,
                        "is_active": True,
                        "is_staff": is_staff,
                        "is_superuser": False,
                    }
                )
            for email, name, phone in CUSTOMER_LOGINS:
                rows.append(
                    {
                        "email": email,
                        "name": name,
                        "phone": phone,
                        "role": "CUSTOMER",
                        "is_active": True,
                        "is_staff": False,
                        "is_superuser": False,
                    }
                )

        self.users = []
        for row in rows:
            user = User.objects.filter(email=row["email"]).first()
            if user is None:
                user = User(email=row["email"])
            user.name = row["name"]
            user.phone = row.get("phone", "")
            user.role = row["role"]
            user.is_active = row.get("is_active", True)
            user.is_staff = row.get("is_staff", False)
            user.is_superuser = row.get("is_superuser", False)
            user.set_password(DEMO_PASSWORD)
            user.save()
            self.users.append(user)
            if user.role == "SUPPORT":
                self.support_users.append(user)
            elif user.role == "MARKETING":
                self.marketing_users.append(user)
            elif user.role == "HR_FINANCE":
                self.finance_users.append(user)
            elif user.role == "MANAGER":
                self.manager_users.append(user)
            elif user.role == "CUSTOMER":
                self.customer_login_users.append(user)

        self._stamp(self.users, _at(SEED_ANCHOR - timedelta(days=400), 9))

    def seed_customers(self):
        from support.models import Customer

        fixture = {
            row["email"]: row for row in _fixture_fields("support", "customers_small.json")
        }
        selected = [
            row for row in CUSTOMERS
            if self.demo or row[2] in MINIMAL_CUSTOMERS
        ]
        self.customers = []
        for name, company, email, phone, area, since, notes, _loyal in selected:
            fixture_row = fixture.get(email, {})
            customer = Customer.objects.filter(email=email).first()
            if customer is None:
                customer = Customer(email=email)
            customer.name = fixture_row.get("name", name)
            customer.company = fixture_row.get("company", company)
            customer.phone = fixture_row.get("phone", phone)
            customer.area = fixture_row.get("area", area)
            customer.since = date.fromisoformat(fixture_row.get("since", since))
            customer.notes = fixture_row.get("notes", notes)
            customer.is_active = True
            customer.save()
            self.customers.append(customer)

        # accounts pass 2: back-link the CUSTOMER logins by e-mail.
        for login in self.customer_login_users:
            customer = next(
                (row for row in self.customers if row.email == login.email), None
            )
            if customer is not None:
                # Queryset update bypasses auto_now so the deterministic
                # timestamp frozen in seed_accounts() survives.
                type(login).objects.filter(pk=login.pk).update(customer=customer)
                login.customer = customer

        self._stamp(self.customers, _at(SEED_ANCHOR - timedelta(days=200), 10))

    def seed_suppliers(self):
        from supplychain.models import Supplier

        selected = [
            row for row in SUPPLIERS
            if self.demo or row[0] in MINIMAL_SUPPLIERS
        ]
        self.suppliers = []
        for name, contact, phone, email, country, kind in selected:
            supplier = Supplier.objects.filter(name=name).first()
            if supplier is None:
                supplier = Supplier(name=name)
            supplier.contact_person = contact
            supplier.phone = phone
            supplier.email = email
            supplier.country = country
            supplier.kind = kind
            supplier.is_active = True
            supplier.save()
            self.suppliers.append(supplier)

        self._stamp(self.suppliers, _at(SEED_ANCHOR - timedelta(days=350), 11))

    def seed_stock(self):
        from inventory.models import StockItem

        by_name = {supplier.name: supplier for supplier in self.suppliers}
        selected = [row for row in STOCK if self.demo or row[0] in MINIMAL_SKUS]
        self.stock = []
        self.price_by_sku = {}
        for sku, name, _unit, reorder, location, supplier_name, price in selected:
            if sku in OUT_OF_STOCK:
                quantity = 0
            elif sku in LOW_STOCK:
                quantity = self.rng.randint(1, max(reorder - 1, 1))
            else:
                quantity = reorder + self.rng.randint(5, max(10, reorder))

            item = StockItem.objects.filter(sku=sku).first()
            if item is None:
                item = StockItem(sku=sku)
            item.name = name
            item.quantity = quantity
            item.reorder_level = reorder
            item.location = location
            item.supplier = by_name.get(supplier_name)
            item.save()
            self.stock.append(item)
            self.price_by_sku[sku] = _money(price)

        self._stamp(self.stock, _at(SEED_ANCHOR - timedelta(days=120), 8))

    def seed_employees(self):
        from finance.models import Employee

        selected = [
            row for row in EMPLOYEES
            if self.demo or row[0] in MINIMAL_EMPLOYEES
        ]
        self.employees = []
        for name, designation, phone, email, basic, joined in selected:
            employee = Employee.objects.filter(email=email).first()
            if employee is None:
                employee = Employee(email=email)
            employee.name = name
            employee.designation = designation
            employee.phone = phone
            employee.basic_salary = _money(basic)
            employee.joined_on = date.fromisoformat(joined)
            employee.is_active = True
            employee.save()
            self.employees.append(employee)

        self._stamp(self.employees, _at(SEED_ANCHOR - timedelta(days=300), 9))

    def seed_festivals(self):
        from automation.models import FestivalEvent

        rows = _fixture_fields("automation", "festivals.json")
        selected = [
            row for row in rows
            if self.demo or row["name"] in MINIMAL_FESTIVALS
        ]
        self.festivals = []
        for row in selected:
            when = date.fromisoformat(row["date"])
            festival = FestivalEvent.objects.filter(name=row["name"], date=when).first()
            if festival is None:
                festival = FestivalEvent(name=row["name"], date=when)
            festival.kind = row.get("kind", FestivalEvent.FestivalKind.FESTIVAL)
            festival.greeting_tag = row.get("greeting_tag", "")
            festival.remind_before_days = row.get("remind_before_days", 21)
            festival.save()
            self.festivals.append(festival)

        self._stamp(self.festivals, _at(SEED_ANCHOR - timedelta(days=400), 11))

    # -- generated ERP volume ----------------------------------------------
    def seed_orders(self):
        from supplychain.models import OrderStatus, SupplyOrder, SupplyOrderItem

        import_suppliers = [s for s in self.suppliers if s.kind == "INTERNATIONAL"]
        local_suppliers = [s for s in self.suppliers if s.kind == "LOCAL_VENDOR"]
        stock_by_supplier: dict[int, list] = {}
        for item in self.stock:
            stock_by_supplier.setdefault(item.supplier_id, []).append(item)

        if self.demo:
            import_statuses = (
                [OrderStatus.DRAFT]
                + [OrderStatus.PLACED] * 2
                + [OrderStatus.IN_TRANSIT] * 4
                + [OrderStatus.AT_CUSTOMS] * 3
                + [OrderStatus.DELIVERED] * 4
            )
            local_statuses = (
                [OrderStatus.DRAFT] * 2
                + [OrderStatus.PLACED] * 8
                + [OrderStatus.DELIVERED] * 14
                + [OrderStatus.CANCELLED] * 2
            )
        else:
            import_statuses = [OrderStatus.PLACED, OrderStatus.AT_CUSTOMS]
            local_statuses = (
                [OrderStatus.PLACED] * 2 + [OrderStatus.DELIVERED] * 2
            )

        self.orders = []
        self.delivered_orders = []
        customs_dates = [date(2027, 2, 19), date(2027, 2, 20), date(2027, 2, 22)]
        customs_index = 0

        for kind, statuses, suppliers, prefix in (
            ("IMPORT", import_statuses, import_suppliers, "IMP"),
            ("LOCAL_VENDOR", local_statuses, local_suppliers, "LCL"),
        ):
            for index, status in enumerate(statuses, start=1):
                supplier = suppliers[(index - 1) % len(suppliers)]
                order_date = SEED_ANCHOR - timedelta(days=self.rng.randint(5, 48))
                if status == OrderStatus.AT_CUSTOMS:
                    expected = customs_dates[customs_index % len(customs_dates)]
                    customs_index += 1
                elif status == OrderStatus.IN_TRANSIT:
                    expected = SEED_ANCHOR + timedelta(days=self.rng.randint(2, 12))
                elif status == OrderStatus.PLACED:
                    expected = SEED_ANCHOR + timedelta(days=self.rng.randint(7, 25))
                elif status == OrderStatus.DELIVERED:
                    expected = order_date + timedelta(days=self.rng.randint(3, 12))
                else:
                    expected = SEED_ANCHOR + timedelta(days=self.rng.randint(10, 30))

                region = ("Dhaka", "Chattogram", "Sylhet")[(index - 1) % 3]
                order = SupplyOrder.objects.create(
                    reference=f"{prefix}-2027-{index:03d}",
                    supplier=supplier,
                    kind=kind,
                    region=region,
                    order_date=order_date,
                    expected_date=expected,
                    amount=ZERO,
                    status=status,
                )

                candidates = stock_by_supplier.get(supplier.id) or self.stock
                amount = ZERO
                for _line in range(3):
                    item = self.rng.choice(candidates)
                    quantity = self.rng.randint(5, 80)
                    unit_price = self.price_by_sku[item.sku]
                    SupplyOrderItem.objects.create(
                        order=order,
                        stock_item=item,
                        description=item.name,
                        quantity=quantity,
                        unit_price=unit_price,
                    )
                    amount += _money(quantity) * unit_price
                order.amount = _money(amount)
                order.save(update_fields=["amount", "updated_at"])

                self.orders.append(order)
                if status == OrderStatus.DELIVERED:
                    self.delivered_orders.append(order)

        self._stamp_orders(self.orders)

    def _stamp_orders(self, orders):
        from supplychain.models import SupplyOrder, SupplyOrderItem

        for order in orders:
            order.created_at = _at(order.order_date, 10)
            order.updated_at = _at(order.order_date, 10)
        if orders:
            SupplyOrder.objects.bulk_update(
                orders, ["created_at", "updated_at"]
            )
        items = list(SupplyOrderItem.objects.filter(order__in=orders))
        for item in items:
            when = _at(item.order.order_date, 10)
            item.created_at = when
            item.updated_at = when
        if items:
            SupplyOrderItem.objects.bulk_update(
                items, ["created_at", "updated_at"]
            )

    def seed_stock_movements(self):
        from inventory.models import StockMovement

        target = 120 if self.demo else 24
        reasons = (
            "Stock adjustment after physical count",
            "Damaged in transit",
            "Issued on customer invoice",
            "Received from local vendor",
            "Sample sent to customer",
            "Returned by customer",
        )
        movements = []
        for index in range(target):
            item = self.stock[index % len(self.stock)]
            change = self.rng.choice([-45, -30, -20, -12, -8, 5, 8, 12, 20, 30, 45, 60])
            if change == 0:
                change = 10
            movement = StockMovement.objects.create(
                stock=item,
                change=change,
                reason=reasons[index % len(reasons)],
                user=self.rng.choice(self.support_users + self.finance_users),
            )
            when = _at(
                SEED_ANCHOR - timedelta(days=self.rng.randint(0, 110)),
                self.rng.randint(9, 18),
                self.rng.randint(0, 59),
            )
            movement.created_at = when
            movements.append(movement)
        # StockMovement is append-only: it has no updated_at column.
        StockMovement.objects.bulk_update(movements, ["created_at"])

    def seed_payroll(self):
        from finance.models import PayrollRun, PayrollStatus

        if self.demo:
            periods = (
                (2026, 11, PayrollStatus.PROCESSED),
                (2026, 12, PayrollStatus.PROCESSED),
                (2027, 1, PayrollStatus.DRAFT),
                (2027, 2, PayrollStatus.DRAFT),
            )
        else:
            periods = (
                (2026, 12, PayrollStatus.PROCESSED),
                (2027, 2, PayrollStatus.DRAFT),
            )

        self.payroll_runs = []
        self.processed_payroll = []
        advance_names = {"Nazmul Hossain", "Sumaiya Akter", "Abdul Malek"}
        for year, month, status in periods:
            for employee in self.employees:
                gross = _money(employee.basic_salary)
                tax = _money(gross * Decimal("0.05"))
                advance = (
                    _money(5000)
                    if employee.name in advance_names
                    else ZERO
                )
                run = PayrollRun.objects.create(
                    employee=employee,
                    period_month=month,
                    period_year=year,
                    gross=gross,
                    deduction=_money(tax + advance),
                    status=status,
                )
                run.created_at = _at(_month_end(date(year, month, 1)), 18)
                run.updated_at = run.created_at
                self.payroll_runs.append(run)
                if status == PayrollStatus.PROCESSED:
                    self.processed_payroll.append(run)
        PayrollRun.objects.bulk_update(
            self.payroll_runs, ["created_at", "updated_at"]
        )

    def seed_payables(self):
        from finance.models import Payable, PayStatus

        if self.demo:
            buckets = (["0-30"] * 16 + ["31-60"] * 8 + ["61-90"] * 4 + ["90+"] * 2)
        else:
            buckets = (["0-30"] * 3 + ["90+"] * 1)

        self.payables = []
        self.paid_payables = []
        for index, bucket in enumerate(buckets):
            supplier = self.suppliers[index % len(self.suppliers)]
            due = self._bucket_due(bucket)
            if index == 0:
                status = PayStatus.OVERDUE
                due = min(due, SEED_ANCHOR - timedelta(days=1))
            elif index % 4 == 0:
                status = PayStatus.PAID
            else:
                status = PayStatus.UNPAID
            payable = Payable.objects.create(
                supplier=supplier,
                amount=_money(self.rng.randint(20000, 420000)),
                due_date=due,
                status=status,
            )
            when = _at(due - timedelta(days=7), 12)
            payable.created_at = when
            payable.updated_at = when
            self.payables.append(payable)
            if status == PayStatus.PAID:
                self.paid_payables.append(payable)
        Payable.objects.bulk_update(
            self.payables, ["created_at", "updated_at"]
        )

    def _bucket_due(self, bucket: str) -> date:
        if bucket == "0-30":
            return SEED_ANCHOR + timedelta(days=self.rng.randint(-25, 15))
        if bucket == "31-60":
            return SEED_ANCHOR - timedelta(days=self.rng.randint(31, 60))
        if bucket == "61-90":
            return SEED_ANCHOR - timedelta(days=self.rng.randint(61, 90))
        return SEED_ANCHOR - timedelta(days=self.rng.randint(95, 150))

    def seed_invoices(self):
        from finance.models import (
            Invoice,
            InvoiceLine,
            InvoiceStatus,
            PayStatus,
            Receivable,
        )

        # (status, aging bucket, linked receivable?) — §3.4 aging contract.
        specs: list[tuple[str, str | None, bool]] = []
        if self.demo:
            specs += [("PAID", "90+", True)] * 6
            specs += [("PAID", "61-90", True)] * 4
            specs += [("PAID", "31-60", True)] * 6
            specs += [("PAID", "0-30", True)] * 9
            specs += [("SENT", "0-30", True)] * 8
            specs += [("SENT", "31-60", True)] * 3
            specs += [("SENT", "61-90", True)] * 1
            specs += [("OVERDUE", "0-30", True)] * 3
            specs += [("OVERDUE", "31-60", True)] * 2
            specs += [("OVERDUE", "61-90", True)] * 3
            specs += [("SENT", "90+", True)] * 2
            specs += [("SENT", None, False)] * 6
            specs += [("DRAFT", None, False)] * 5
            specs += [("VOID", None, False)] * 2
        else:
            specs += [("PAID", "0-30", True)] * 3
            specs += [("OVERDUE", "0-30", True)] * 1
            specs += [("OVERDUE", "90+", True)] * 1
            specs += [("SENT", "0-30", True)] * 1
            specs += [("SENT", None, False)] * 1
            specs += [("DRAFT", None, False)] * 1

        built = []
        for index, (status, bucket, linked) in enumerate(specs):
            terms = self.rng.choice([15, 30])
            if bucket:
                due = self._bucket_due(bucket)
                if status == "OVERDUE":
                    due = min(due, SEED_ANCHOR - timedelta(days=1))
                issued = due - timedelta(days=terms)
                # Invoices exist only up to the day before the anchor; a
                # future due date with short terms must not push issued_on
                # past 2027-02-16.
                latest_issue = SEED_ANCHOR - timedelta(days=2)
                if issued > latest_issue:
                    issued = latest_issue
                    due = issued + timedelta(days=terms)
            else:
                issued = SEED_ANCHOR - timedelta(days=self.rng.randint(0, 45))
                due = issued + timedelta(days=terms)
            customer = (
                self.customers[0]
                if index < 2
                else self.rng.choice(self.customers)
            )
            built.append(
                {
                    "status": status,
                    "bucket": bucket,
                    "linked": linked,
                    "issued": issued,
                    "due": due,
                    "customer": customer,
                }
            )

        built.sort(key=lambda row: (row["issued"], row["customer"].pk))
        self.invoices = []
        self.invoice_by_number = {}
        self.receivables = []
        self.paid_receivables = []
        for sequence, spec in enumerate(built, start=1):
            customer = spec["customer"]
            lines = []
            subtotal = ZERO
            for _line in range(2):
                item = self.rng.choice(self.stock)
                quantity = self.rng.randint(2, 35)
                unit_price = self.price_by_sku[item.sku]
                lines.append((item, quantity, unit_price))
                subtotal += _money(quantity) * unit_price
            subtotal = _money(subtotal)
            tax = _money(subtotal * Decimal("0.05"))
            invoice = Invoice.objects.create(
                number=f"INV-2027-{sequence:04d}",
                customer=customer,
                issued_on=spec["issued"],
                due_on=spec["due"],
                subtotal=subtotal,
                tax=tax,
                status=spec["status"],
            )
            for item, quantity, unit_price in lines:
                InvoiceLine.objects.create(
                    invoice=invoice,
                    stock_item=item,
                    description=item.name,
                    quantity=quantity,
                    unit_price=unit_price,
                )
            self.invoices.append(invoice)
            self.invoice_by_number[invoice.number] = invoice

            if spec["linked"]:
                status_map = {
                    "PAID": PayStatus.PAID,
                    "OVERDUE": PayStatus.OVERDUE,
                    "SENT": PayStatus.UNPAID,
                }
                receivable = Receivable.objects.create(
                    customer=customer,
                    amount=_money(invoice.total),
                    due_date=invoice.due_on,
                    status=status_map[invoice.status],
                )
                when = _at(invoice.issued_on, 11)
                receivable.created_at = when
                receivable.updated_at = when
                self.receivables.append(receivable)
                if invoice.status == InvoiceStatus.PAID:
                    self.paid_receivables.append(receivable)

        self._stamp_invoices()

    def _stamp_invoices(self):
        from finance.models import Invoice, InvoiceLine, Receivable

        for invoice in self.invoices:
            invoice.created_at = _at(invoice.issued_on, 10)
            invoice.updated_at = invoice.created_at
        Invoice.objects.bulk_update(
            self.invoices, ["created_at", "updated_at"]
        )
        lines = list(InvoiceLine.objects.filter(invoice__in=self.invoices))
        for line in lines:
            when = _at(line.invoice.issued_on, 10)
            line.created_at = when
            line.updated_at = when
        InvoiceLine.objects.bulk_update(lines, ["created_at", "updated_at"])
        if self.receivables:
            Receivable.objects.bulk_update(
                self.receivables, ["created_at", "updated_at"]
            )

    def seed_ledger(self):
        from finance.models import (
            FinanceType,
            LedgerEntry,
            PayStatus,
        )

        targets = (
            {
                "SALES_RECEIPT": 78,
                "OTHER_INCOME": 8,
                "PURCHASE_PAYMENT": 50,
                "PAYROLL": 24,
                "RENT": 12,
                "UTILITIES": 12,
                "LOGISTICS": 14,
                "TAX": 8,
                "MISC_EXPENSE": 14,
            }
            if self.demo
            else {
                "SALES_RECEIPT": 8,
                "OTHER_INCOME": 2,
                "PURCHASE_PAYMENT": 5,
                "PAYROLL": 4,
                "RENT": 2,
                "UTILITIES": 1,
                "LOGISTICS": 1,
                "TAX": 1,
                "MISC_EXPENSE": 1,
            }
        )
        rows: list[dict] = []

        def add(type_, amount, when, description, counterparty="", **links):
            # The ledger span is fixed: 2026-03-01 .. 2027-02-28 (§3.5).
            when = min(max(when, date(2026, 3, 1)), date(2027, 2, 28))
            rows.append(
                {
                    "type": FinanceType(type_).value,
                    "amount": _money(amount),
                    "date": when,
                    "description": description,
                    "counterparty": counterparty,
                    "user": self.finance_users[0] if self.finance_users else None,
                    **links,
                }
            )

        all_months = list(_month_iter(date(2026, 3, 1), 12))
        # Minimal still spans the full twelve months: rent in the first and
        # last month, every other bucket spread by month_slot().
        months = all_months if self.demo else [all_months[0], all_months[-1]]

        # Monthly rent and utilities (minimal keeps one utilities row only).
        for index, first in enumerate(months):
            add(
                "RENT",
                85000 + index * 1500,
                first,
                f"Warehouse rent for {first:%B %Y}",
                "Dhaka Central Warehouse",
            )
            if self.demo or index == 0:
                add(
                    "UTILITIES",
                    11500 + self.rng.randint(0, 4500),
                    first + timedelta(days=4),
                    f"Electricity and water bill {first:%B %Y}",
                    "DPDC / WASA",
                )

        # Payroll: exactly one PAYROLL entry per processed run.
        for run in self.processed_payroll:
            add(
                "PAYROLL",
                run.net,
                _month_end(date(run.period_year, run.period_month, 1)),
                f"Payroll {run.employee.name} {run.period_month:02d}/{run.period_year}",
                run.employee.name,
                payroll_run=run,
            )

        # Sales receipts for paid invoices (linked to their receivable).
        for receivable in self.paid_receivables:
            add(
                "SALES_RECEIPT",
                receivable.amount,
                max(receivable.due_date - timedelta(days=self.rng.randint(0, 6)),
                    date(2026, 3, 1)),
                f"Payment received against invoice for {receivable.customer.company}",
                receivable.customer.company,
                receivable=receivable,
            )

        # Purchase payments for delivered orders.
        for order in self.delivered_orders:
            add(
                "PURCHASE_PAYMENT",
                order.amount,
                order.order_date + timedelta(days=self.rng.randint(1, 5)),
                f"Purchase {order.reference} from {order.supplier.name}",
                order.supplier.name,
            )

        # Purchase payments for settled supplier bills.
        for payable in self.paid_payables:
            add(
                "PURCHASE_PAYMENT",
                payable.amount,
                max(payable.due_date - timedelta(days=self.rng.randint(0, 5)),
                    date(2026, 3, 1)),
                f"Payment of supplier bill for {payable.supplier.name}",
                payable.supplier.name,
                payable=payable,
            )

        def fill(type_, target, builder):
            missing = target - sum(1 for row in rows if row["type"] == type_)
            for index in range(max(missing, 0)):
                builder(index)

        def month_slot(index):
            first = all_months[index % len(all_months)]
            return first + timedelta(days=self.rng.randint(1, 26))

        fill(
            "SALES_RECEIPT",
            targets["SALES_RECEIPT"],
            lambda index: add(
                "SALES_RECEIPT",
                self.rng.randint(18000, 260000),
                month_slot(index),
                f"Payment received against invoice INV-2026-{self.rng.randint(1, 400):04d}",
                self.rng.choice(self.customers).company,
            ),
        )
        fill(
            "PURCHASE_PAYMENT",
            targets["PURCHASE_PAYMENT"],
            lambda index: add(
                "PURCHASE_PAYMENT",
                self.rng.randint(45000, 480000),
                month_slot(index + 3),
                f"Payment to {self.rng.choice(self.suppliers).name} for supply order",
                "Supplier settlement",
            ),
        )
        fill(
            "OTHER_INCOME",
            targets["OTHER_INCOME"],
            lambda index: add(
                "OTHER_INCOME",
                self.rng.randint(9000, 65000),
                month_slot(index + 1),
                "Scrap sale and delivery charges",
                "Misc. income",
            ),
        )
        fill(
            "LOGISTICS",
            targets["LOGISTICS"],
            lambda index: add(
                "LOGISTICS",
                self.rng.randint(3500, 26000),
                month_slot(index + 2),
                "Courier, freight and delivery costs",
                "Logistics",
            ),
        )
        fill(
            "TAX",
            targets["TAX"],
            lambda index: add(
                "TAX",
                self.rng.randint(22000, 85000),
                month_slot(index + 4),
                "VAT and income tax payment",
                "NBR",
            ),
        )
        fill(
            "MISC_EXPENSE",
            targets["MISC_EXPENSE"],
            lambda index: add(
                "MISC_EXPENSE",
                self.rng.randint(2500, 32000),
                month_slot(index + 5),
                "Office supplies, repairs and Refreshment",
                "Office",
            ),
        )

        # Guard the volume contract before writing anything.
        for type_, target in targets.items():
            actual = sum(1 for row in rows if row["type"] == type_)
            if actual != target:
                raise RuntimeError(
                    f"ledger type {type_} generated {actual} rows, expected {target}"
                )

        entries = [LedgerEntry.objects.create(**row) for row in rows]
        self.ledger_entries = entries
        self._stamp(entries, _at(SEED_ANCHOR - timedelta(days=1), 18))

    # -- generated CRM volume ----------------------------------------------
    def seed_tickets(self):
        from support.models import Ticket, TicketMessage

        if self.demo:
            source_counts = {
                "WHATSAPP": 45,
                "MESSENGER": 20,
                "EMAIL": 15,
                "PHONE": 10,
                "PORTAL": 10,
            }
            status_counts = {
                "NEW": 12,
                "OPEN": 20,
                "IN_PROGRESS": 18,
                "WAITING_CUSTOMER": 10,
                "RESOLVED": 30,
                "CLOSED": 10,
            }
            reply_target = 160
        else:
            source_counts = {
                "WHATSAPP": 4,
                "MESSENGER": 2,
                "EMAIL": 2,
                "PHONE": 1,
                "PORTAL": 1,
            }
            status_counts = {
                "NEW": 2,
                "OPEN": 2,
                "IN_PROGRESS": 1,
                "WAITING_CUSTOMER": 1,
                "RESOLVED": 3,
                "CLOSED": 1,
            }
            reply_target = 16

        sources = [value for value, count in source_counts.items() for _ in range(count)]
        statuses = [value for value, count in status_counts.items() for _ in range(count)]
        self.rng.shuffle(sources)
        self.rng.shuffle(statuses)

        # Move (never overwrite) the demo story's named escalations to the
        # front so the source/status mix stays exact.
        def _pull(values, value, position):
            try:
                index = values.index(value, position)
            except ValueError:
                return
            values[position], values[index] = values[index], values[position]

        _pull(sources, "PHONE", 0)
        _pull(sources, "WHATSAPP", 1)
        _pull(statuses, "OPEN", 0)
        _pull(statuses, "OPEN", 1)
        # The last two rows are created on the anchor itself (§3.3).
        anchor_indices = {len(sources) - 2, len(sources) - 1}

        references = [order.reference for order in self.orders]
        tickets = []
        for index, (source, status) in enumerate(zip(sources, statuses)):
            customer = self.customers[index % len(self.customers)]
            if index < 2:
                reference = next(
                    (
                        order.reference
                        for order in self.orders
                        if order.status == "AT_CUSTOMS"
                    ),
                    references[0],
                )
            else:
                reference = self.rng.choice(references)
            sku = self.rng.choice(self.stock).sku
            body_index = 7 if index == 0 else 0 if index == 1 else index
            body = TICKET_BODIES[body_index % len(TICKET_BODIES)].format(
                reference=reference, sku=sku, name=customer.company
            )
            title = (
                TICKET_TITLES[7]
                if index == 0
                else TICKET_TITLES[0]
                if index == 1
                else TICKET_TITLES[index % len(TICKET_TITLES)]
            )
            if index in anchor_indices:
                created = _at(SEED_ANCHOR, 9 + index % 5, index * 7 % 60)
            else:
                created = _at(
                    SEED_ANCHOR - timedelta(days=self.rng.randint(1, 45)),
                    self.rng.randint(8, 19),
                    self.rng.randint(0, 59),
                )
            priority = (
                "URGENT"
                if index == 0
                else "HIGH"
                if index == 1
                else self.rng.choice(["LOW", "MEDIUM", "MEDIUM", "HIGH"])
            )
            created_by = None
            if source == "PORTAL":
                created_by = next(
                    (
                        login
                        for login in self.customer_login_users
                        if login.customer_id == customer.pk
                    ),
                    None,
                )
            ticket = Ticket.objects.create(
                customer=customer,
                title=title,
                description=body,
                source=source,
                status=status,
                priority=priority,
                assigned_to=(
                    None
                    if status == "NEW"
                    else self.rng.choice(self.support_users)
                ),
                created_by=created_by,
            )
            tickets.append({"obj": ticket, "created": created, "replies": 2 if status == "RESOLVED" else 0})

        # Reply allocation: every non-NEW ticket gets one public staff reply,
        # RESOLVED gets two, then the remaining budget is spread over active
        # threads.  This keeps first-response statistics non-zero.
        for row in tickets:
            if row["obj"].status == "NEW":
                row["replies"] = 0
            elif row["obj"].status == "RESOLVED":
                row["replies"] = 2
            else:
                row["replies"] = 1
        allocated = sum(row["replies"] for row in tickets)
        cursor = 0
        while allocated < reply_target:
            row = tickets[cursor % len(tickets)]
            if row["obj"].status != "NEW":
                row["replies"] += 1
                allocated += 1
            cursor += 1

        messages = []
        for row in tickets:
            ticket = row["obj"]
            opening = TicketMessage.objects.create(
                ticket=ticket,
                sender_user=None,
                body=ticket.description,
            )
            messages.append(
                {
                    "obj": opening,
                    "created": row["created"] + timedelta(minutes=2),
                    "updated": row["created"] + timedelta(minutes=2),
                }
            )
            last = row["created"] + timedelta(minutes=2)
            for reply_index in range(row["replies"]):
                last = last + timedelta(
                    minutes=self.rng.randint(25, 240),
                    hours=reply_index * 3,
                )
                internal = reply_index >= 2 and self.rng.random() < 0.15
                reply = TicketMessage.objects.create(
                    ticket=ticket,
                    sender_user=self.rng.choice(self.support_users),
                    body=(
                        "Internal note: customer asked for an update; warehouse checking stock."
                        if internal
                        else REPLY_BODIES[(ticket.pk + reply_index) % len(REPLY_BODIES)]
                    ),
                    is_internal_note=internal,
                )
                messages.append(
                    {"obj": reply, "created": last, "updated": last}
                )
            ticket.created_at = row["created"]
            ticket.updated_at = last

        for row in messages:
            row["obj"].created_at = row["created"]
            row["obj"].updated_at = row["updated"]
        TicketMessage.objects.bulk_update(
            [row["obj"] for row in messages], ["created_at", "updated_at"]
        )
        # On the demo day itself the support dashboard's "resolved today"
        # tile must not be empty: three resolved threads carry an anchor-day
        # update timestamp (deterministic — never wall clock).  bulk_update
        # is required because auto_now would overwrite a plain save().
        resolved = [
            row["obj"] for row in tickets
            if row["obj"].status == "RESOLVED"
        ]
        for offset, ticket in enumerate(resolved[:3]):
            ticket.updated_at = _at(SEED_ANCHOR, 15 + offset, offset * 11)
        from support.models import Ticket as TicketModel

        TicketModel.objects.bulk_update(
            [row["obj"] for row in tickets], ["created_at", "updated_at"]
        )
        self.tickets = [row["obj"] for row in tickets]
        self.ticket_messages = [row["obj"] for row in messages]

    def seed_opportunities(self):
        from sales.models import SalesOpportunity, SalesStage, StageEvent

        if self.demo:
            stage_counts = {
                "NEW_LEAD": 7,
                "CONTACTED": 6,
                "QUALIFIED": 5,
                "PROPOSAL_SENT": 5,
                "NEGOTIATION": 4,
                "WON": 18,
                "LOST": 10,
            }
        else:
            stage_counts = {
                "NEW_LEAD": 2,
                "CONTACTED": 1,
                "QUALIFIED": 2,
                "PROPOSAL_SENT": 1,
                "NEGOTIATION": 1,
                "WON": 2,
                "LOST": 1,
            }

        loyal = [
            customer for customer in self.customers
            if customer.email in {
                "rafiq@rahmantraders.com.bd",
                "shahid@alamelectronics.com.bd",
                "imran@chowdhurydist.com.bd",
                "karim@ctgsteelmart.com.bd",
                "golam@sylhethardware.com.bd",
                "aziz@rajshahidist.bd",
            }
        ] or list(self.customers)
        non_loyal = [c for c in self.customers if c not in loyal]

        title_stems = (
            "Annual LED panel restock",
            "Spring cotton fabric supply",
            "Chattogram showroom lighting upgrade",
            "Ramadan hamper packaging order",
            "Winter clearance bulk purchase",
            "New outlet stock package",
            "Frozen fish weekly supply",
            "Cosmetic gift set launch",
            "MCB board replacement project",
            "Pohela Boishakh fabric collection",
            "Warehouse racking and fittings",
            "Signage screens for new branch",
        )

        # Demo stage order keeps exactly 18 WON across the six loyal accounts.
        stage_rows = []
        won_index = 0
        for stage, count in stage_counts.items():
            for _ in range(count):
                if stage == "WON":
                    customer = loyal[won_index % len(loyal)]
                    won_index += 1
                elif stage == "LOST":
                    pool = non_loyal or self.customers
                    customer = self.rng.choice(pool)
                else:
                    customer = self.rng.choice(self.customers)
                stage_rows.append((stage, customer))

        open_rows = [row for row in stage_rows if row[0] not in {"WON", "LOST"}]
        overdue_open = set(id(row) for row in open_rows[:4])

        self.opportunities = []
        for index, (stage, customer) in enumerate(stage_rows):
            title = f"{title_stems[index % len(title_stems)]} — {customer.company}"
            amount = _money(self.rng.randint(55000, 900000))
            if stage in {"WON", "LOST"}:
                if stage == "WON" and index < 6:
                    closed = SEED_ANCHOR - timedelta(days=self.rng.randint(78, 99))
                else:
                    closed = SEED_ANCHOR - timedelta(days=self.rng.randint(5, 190))
                expected = closed + timedelta(days=self.rng.randint(-10, 10))
                lost_reason = (
                    LOST_REASONS[index % len(LOST_REASONS)]
                    if stage == "LOST"
                    else ""
                )
            else:
                if index in overdue_open:
                    expected = SEED_ANCHOR - timedelta(days=self.rng.randint(1, 20))
                else:
                    expected = SEED_ANCHOR + timedelta(days=self.rng.randint(3, 75))
                closed = None
                lost_reason = ""

            opportunity = SalesOpportunity.objects.create(
                customer=customer,
                title=title,
                amount=amount,
                stage=stage,
                expected_close_date=expected,
                owner=self.rng.choice(self.marketing_users),
                closed_at=closed,
                lost_reason=lost_reason,
            )
            created = (closed or expected) - timedelta(
                days=self.rng.randint(20, 80)
            )
            opportunity.created_at = _at(created, 11)
            opportunity.updated_at = _at(closed or SEED_ANCHOR, 16)
            self.opportunities.append(opportunity)
        SalesOpportunity.objects.bulk_update(
            self.opportunities, ["created_at", "updated_at"]
        )

        # Funnel evidence: walk each opportunity through its stage chain and
        # stop after 40 transitions (03 §4 optional model).
        chain = [
            SalesStage.NEW_LEAD,
            SalesStage.CONTACTED,
            SalesStage.QUALIFIED,
            SalesStage.PROPOSAL_SENT,
            SalesStage.NEGOTIATION,
            SalesStage.WON,
        ]
        events_target = 40 if self.demo else 8
        events = []
        for opportunity in self.opportunities:
            if len(events) >= events_target:
                break
            try:
                end = chain.index(SalesStage(opportunity.stage))
            except ValueError:
                end = len(chain) - 1
            for step in range(end):
                if len(events) >= events_target:
                    break
                from_stage = chain[step]
                to_stage = chain[step + 1]
                event = StageEvent.objects.create(
                    opportunity=opportunity,
                    from_stage=from_stage,
                    to_stage=to_stage,
                    user=opportunity.owner,
                )
                when = opportunity.created_at + timedelta(days=(step + 1) * 6)
                event.created_at = min(when, _at(SEED_ANCHOR, 17))
                event.updated_at = event.created_at
                events.append(event)
        StageEvent.objects.bulk_update(events, ["created_at", "updated_at"])

    # -- automation volume --------------------------------------------------
    def seed_campaigns(self):
        from automation.models import (
            AutomationRule,
            Campaign,
            NotificationJob,
            RecipientLog,
        )
        CampaignStatus = Campaign.CampaignStatus

        festival_by_name = {festival.name: festival for festival in self.festivals}
        eid = festival_by_name.get("Eid-ul-Fitr")
        boishakh = festival_by_name.get("Pohela Boishakh (1434)")
        language = festival_by_name.get(
            "International Mother Language Day (Shaheed Day)"
        )
        ramadan = festival_by_name.get("Ramadan Start")

        specs = []
        if self.demo:
            specs = [
                ("Eid-ul-Fitr Greeting 2027", "SCHEDULED", eid, _at(date(2027, 3, 3), 10), {"loyal": True, "area": "Dhaka"}),
                ("Pohela Boishakh 1434", "SCHEDULED", boishakh, _at(date(2027, 4, 7), 10), {"area": "Dhaka"}),
                ("Language Day Offer", "QUEUED", language, None, {"loyal": True}),
                ("Ramadan Iftar Bundle", "QUEUED", ramadan, None, {}),
                ("Durga Puja 2026", "SENT", None, _at(date(2026, 10, 15), 10), {}),
                ("Winter Clearance 2026", "SENT", None, _at(date(2026, 12, 1), 10), {"area": "Chattogram"}),
                ("Eid-ul-Adha 2026", "SENT", None, _at(date(2026, 5, 20), 10), {"loyal": True}),
                ("Corporate Gift Boxes", "DRAFT", None, None, {"loyal": True}),
                ("New Stock Announcement", "DRAFT", None, None, {}),
                ("Frozen Fish Weekly", "DRAFT", None, None, {"area": "Chattogram"}),
                ("Winter Clearance Follow-up", "DRAFT", None, None, {}),
                ("Ramadan Iftar Bundle — Draft", "DRAFT", ramadan, None, {"area": "Dhaka"}),
            ]
        else:
            specs = [
                ("Language Day Offer", "QUEUED", language, None, {"loyal": True}),
                ("Durga Puja 2026", "SENT", None, _at(date(2026, 10, 15), 10), {}),
                ("Corporate Gift Boxes", "DRAFT", None, None, {"loyal": True}),
            ]

        self.campaigns = []
        for index, (name, status, festival, scheduled, segment) in enumerate(specs):
            created_by = self.marketing_users[index % len(self.marketing_users)]
            sent = self.rng.randint(12, 32) if status == "SENT" else 0
            failed = self.rng.randint(0, 3) if status == "SENT" else 0
            campaign = Campaign.objects.create(
                name=name,
                channel="BOTH" if index % 4 == 0 else "EMAIL",
                festival=festival,
                segment=segment,
                subject=CAMPAIGN_SUBJECTS[index % len(CAMPAIGN_SUBJECTS)],
                body_template=CAMPAIGN_BODIES[index % len(CAMPAIGN_BODIES)],
                status=status,
                scheduled_at=scheduled,
                sent_count=sent,
                failed_count=failed,
                created_by=created_by,
            )
            when = scheduled or _at(
                SEED_ANCHOR - timedelta(days=self.rng.randint(10, 120)),
                self.rng.randint(9, 17),
            )
            campaign.created_at = when - timedelta(days=7)
            campaign.updated_at = when
            self.campaigns.append(campaign)
        from automation.models import Campaign as CampaignModel

        CampaignModel.objects.bulk_update(
            self.campaigns, ["created_at", "updated_at"]
        )

        # Notification jobs: 8 DONE / 2 PENDING / 2 FAILED at demo, none RUNNING.
        sent_campaigns = [
            c for c in self.campaigns if c.status == CampaignStatus.SENT
        ]
        queued_campaigns = [
            c for c in self.campaigns if c.status == CampaignStatus.QUEUED
        ]
        jobs = []
        for campaign in sent_campaigns:
            jobs.append(
                NotificationJob.objects.create(
                    kind="campaign_send",
                    campaign=campaign,
                    status="DONE",
                    payload={
                        "campaign": campaign.name,
                        "recipients": campaign.sent_count + campaign.failed_count,
                    },
                )
            )
        for index in range(5 if self.demo else 0):
            jobs.append(
                NotificationJob.objects.create(
                    kind="festival_offer" if index % 2 == 0 else "low_stock_alert",
                    campaign=None,
                    status="DONE",
                    payload={"batch": index + 1, "channel": "EMAIL"},
                )
            )
        for campaign in queued_campaigns:
            jobs.append(
                NotificationJob.objects.create(
                    kind="campaign_send",
                    campaign=campaign,
                    status="PENDING",
                    payload={"campaign": campaign.name, "recipients": 18},
                )
            )
        failed_target = 2 if self.demo else 0
        for index in range(failed_target):
            jobs.append(
                NotificationJob.objects.create(
                    kind="campaign_send",
                    campaign=None,
                    status="FAILED",
                    payload={"campaign": "Retry batch", "recipients": 4},
                    error_text=JOB_ERROR,
                )
            )
        for index, job in enumerate(jobs):
            when = _at(
                SEED_ANCHOR - timedelta(days=self.rng.randint(1, 90)),
                self.rng.randint(9, 20),
                self.rng.randint(0, 59),
            )
            job.created_at = when
            job.updated_at = when
        NotificationJob.objects.bulk_update(
            jobs, ["created_at", "updated_at"]
        )

        # Recipient evidence: 60 rows at demo, 20 at minimal.
        logs_target = 60 if self.demo else 20
        logs = []
        done_jobs = [job for job in jobs if job.status == "DONE"]
        failed_jobs = [job for job in jobs if job.status == "FAILED"]
        while len(logs) < logs_target:
            if len(logs) % 6 == 5 and failed_jobs:
                job = failed_jobs[len(logs) % len(failed_jobs)]
                ok = False
                error = JOB_ERROR
            else:
                job = done_jobs[len(logs) % len(done_jobs)]
                ok = True
                error = ""
            customer = self.customers[len(logs) % len(self.customers)]
            log = RecipientLog.objects.create(
                job=job,
                email=customer.email,
                ok=ok,
                error=error,
            )
            when = job.created_at + timedelta(minutes=len(logs) * 3)
            log.created_at = when
            log.updated_at = when
            logs.append(log)
        RecipientLog.objects.bulk_update(logs, ["created_at", "updated_at"])

        # One rule per AutomationType; FESTIVAL_OFFER is the demo's live rule.
        # Payloads are normalised through the same validator the UI uses, so the
        # seeded rows can never drift from the accepted shape (WP-5.8 K-4).
        from automation.services_rules import validate_rule

        festival_for_offer = eid or next(iter(self.festivals), None)
        rule_specs = [
            (
                "EMAIL_BLAST",
                {
                    "segment": {"loyal": True},
                    "subject": "A thank-you from {company}",
                    "body_template": "Hello {name}, here is a loyal-customer offer.",
                },
                True,
                None,
                None,
            ),
            (
                "SMS_BLAST",
                {
                    "segment": {"area": "Dhaka"},
                    "subject": "Weekend deal",
                    "body_template": "Hi {name}, this weekend only at {company}.",
                },
                True,
                None,
                None,
            ),
            (
                "FESTIVAL_OFFER",
                {
                    "festival_id": festival_for_offer.pk if festival_for_offer else 0,
                    "channel": "EMAIL",
                    "subject": "Eid Mubarak from {company}",
                    "body_template": "Dear {name}, an Eid offer awaits you.",
                },
                True,
                None,
                festival_for_offer,
            ),
            ("LOW_STOCK_ALERT", {"reorder_level": 10}, True, None, None),
        ]
        self.rules = []
        for type_, rule, active, campaign, festival in rule_specs:
            obj = AutomationRule.objects.create(
                type=type_,
                rule=validate_rule(type_, dict(rule)),
                is_active=active,
                campaign=campaign,
                festival=festival,
            )
            when = _at(SEED_ANCHOR - timedelta(days=60), 9)
            obj.created_at = when
            obj.updated_at = when
            self.rules.append(obj)
        AutomationRule.objects.bulk_update(
            self.rules, ["created_at", "updated_at"]
        )

    def seed_budgets(self):
        from finance.models import Budget

        if self.demo:
            months = list(_month_iter(date(2026, 3, 1), 12))
        else:
            months = list(_month_iter(date(2026, 12, 1), 3))
        categories = ("RENT", "UTILITIES", "LOGISTICS", "PAYROLL", "MISC_EXPENSE")
        self.budgets = []
        for index, first in enumerate(months):
            budget = Budget.objects.create(
                category=categories[index % len(categories)],
                year=first.year,
                month=first.month,
                amount=_money(self.rng.randint(40000, 160000)),
            )
            when = _at(first, 8)
            budget.created_at = when
            budget.updated_at = when
            self.budgets.append(budget)
        Budget.objects.bulk_update(
            self.budgets, ["created_at", "updated_at"]
        )

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _stamp(objs, when):
        if not objs:
            return
        for obj in objs:
            obj.created_at = when
            obj.updated_at = when
        objs[0].__class__.objects.bulk_update(
            objs, ["created_at", "updated_at"]
        )

    def run(self):
        self.seed_accounts()
        self.seed_customers()
        self.seed_employees()
        self.seed_suppliers()
        self.seed_stock()
        self.seed_festivals()
        self.seed_orders()
        self.seed_stock_movements()
        self.seed_payroll()
        self.seed_payables()
        self.seed_invoices()
        self.seed_ledger()
        self.seed_tickets()
        self.seed_opportunities()
        self.seed_campaigns()
        self.seed_budgets()

    def apply_presentation_rebase(self, out):
        """Make the dataset look "current" on the day it is presented.

        The generated volume is anchored to ``SEED_ANCHOR`` for determinism
        and for the festival story. When the demo is run before/after that
        anchor, aging buckets and "this month" reports drift. This optional
        post-pass shifts financial dates by ``today - SEED_ANCHOR`` (preserving
        the designed bucket distribution), re-derives due statuses, marks three
        tickets resolved today and makes two in-transit shipments overdue.
        """
        from datetime import timedelta

        from django.utils import timezone

        from automation.models import (
            Campaign,
            NotificationJob,
            RecipientLog,
        )
        from finance.models import (
            Invoice,
            InvoiceStatus,
            LedgerEntry,
            Payable,
            PayStatus,
            Receivable,
        )
        from inventory.models import StockMovement
        from sales.models import SalesOpportunity, StageEvent
        from supplychain.models import OrderStatus, SupplyOrder
        from support.models import Ticket, TicketMessage

        today = timezone.localdate()
        delta = today - SEED_ANCHOR
        if not delta:
            out.write("present=on — anchor is today, no rebase needed")
            return

        def shifted(value):
            return value + delta if value else value

        payables = list(Payable.objects.all())
        for payable in payables:
            payable.due_date = shifted(payable.due_date)
            if payable.status != PayStatus.PAID:
                payable.status = (
                    PayStatus.OVERDUE
                    if payable.due_date < today
                    else PayStatus.UNPAID
                )
        Payable.objects.bulk_update(payables, ["due_date", "status"])

        receivables = list(Receivable.objects.all())
        for receivable in receivables:
            receivable.due_date = shifted(receivable.due_date)
            if receivable.status != PayStatus.PAID:
                receivable.status = (
                    PayStatus.OVERDUE
                    if receivable.due_date < today
                    else PayStatus.UNPAID
                )
        Receivable.objects.bulk_update(receivables, ["due_date", "status"])

        invoices = list(Invoice.objects.exclude(status=InvoiceStatus.VOID))
        for invoice in invoices:
            invoice.issued_on = shifted(invoice.issued_on)
            invoice.due_on = shifted(invoice.due_on)
            if invoice.status not in (InvoiceStatus.PAID, InvoiceStatus.DRAFT):
                invoice.status = (
                    InvoiceStatus.OVERDUE
                    if invoice.due_on < today
                    else InvoiceStatus.SENT
                )
        Invoice.objects.bulk_update(
            invoices, ["issued_on", "due_on", "status"]
        )

        ledger = list(LedgerEntry.objects.all())
        for entry in ledger:
            entry.date = shifted(entry.date)
        LedgerEntry.objects.bulk_update(ledger, ["date"])

        # CRM dates live beside the financial dates.  Shift them by the same
        # delta so "This month", lead sources, the pipeline trend and the
        # ticket-volume chart show the seeded story whenever the demo runs.
        def shifted_dt(value):
            return value + delta if value else value

        tickets = list(Ticket.objects.all())
        for ticket in tickets:
            ticket.created_at = shifted_dt(ticket.created_at)
            ticket.updated_at = shifted_dt(ticket.updated_at)
        Ticket.objects.bulk_update(tickets, ["created_at", "updated_at"])

        messages = list(TicketMessage.objects.all())
        for message in messages:
            message.created_at = shifted_dt(message.created_at)
            message.updated_at = shifted_dt(message.updated_at)
        TicketMessage.objects.bulk_update(messages, ["created_at", "updated_at"])

        opportunities = list(SalesOpportunity.objects.all())
        for opportunity in opportunities:
            opportunity.created_at = shifted_dt(opportunity.created_at)
            opportunity.updated_at = shifted_dt(opportunity.updated_at)
            opportunity.expected_close_date = shifted(
                opportunity.expected_close_date
            )
            opportunity.closed_at = shifted(opportunity.closed_at)
        SalesOpportunity.objects.bulk_update(
            opportunities,
            ["created_at", "updated_at", "expected_close_date", "closed_at"],
        )
        # A few generated deals can sit just after the anchor.  Shift the
        # whole opportunity set again so the newest created_at is today; this
        # keeps the CRM trend inside the analytics window on every run.
        if opportunities:
            latest_created = max(item.created_at for item in opportunities)
            extra_days = (today - latest_created.date()).days
            if extra_days < 0:
                extra = timedelta(days=extra_days)
                for item in opportunities:
                    item.created_at += extra
                    item.updated_at += extra
                    item.expected_close_date += extra
                    if item.closed_at:
                        item.closed_at += extra
                SalesOpportunity.objects.bulk_update(
                    opportunities,
                    ["created_at", "updated_at", "expected_close_date", "closed_at"],
                )

        stage_events = list(StageEvent.objects.all())
        for event in stage_events:
            event.created_at = shifted_dt(event.created_at)
            event.updated_at = shifted_dt(event.updated_at)
        StageEvent.objects.bulk_update(
            stage_events, ["created_at", "updated_at"]
        )

        orders = list(SupplyOrder.objects.all())
        for order in orders:
            order.order_date = shifted(order.order_date)
            order.expected_date = shifted(order.expected_date)
        SupplyOrder.objects.bulk_update(
            orders, ["order_date", "expected_date"]
        )

        movements = list(StockMovement.objects.all())
        for movement in movements:
            movement.created_at = shifted_dt(movement.created_at)
        StockMovement.objects.bulk_update(movements, ["created_at"])

        campaigns = list(Campaign.objects.all())
        for campaign in campaigns:
            campaign.scheduled_at = shifted_dt(campaign.scheduled_at)
            campaign.created_at = shifted_dt(campaign.created_at)
            campaign.updated_at = shifted_dt(campaign.updated_at)
        Campaign.objects.bulk_update(
            campaigns, ["scheduled_at", "created_at", "updated_at"]
        )

        jobs = list(NotificationJob.objects.all())
        for job in jobs:
            job.created_at = shifted_dt(job.created_at)
            job.updated_at = shifted_dt(job.updated_at)
        NotificationJob.objects.bulk_update(jobs, ["created_at", "updated_at"])

        logs = list(RecipientLog.objects.all())
        for log in logs:
            log.created_at = shifted_dt(log.created_at)
            log.updated_at = shifted_dt(log.updated_at)
        RecipientLog.objects.bulk_update(logs, ["created_at", "updated_at"])

        now = timezone.now()
        resolved = list(
            Ticket.objects.filter(status=Ticket.TicketStatus.RESOLVED).order_by("-id")[:3]
        )
        for ticket in resolved:
            ticket.updated_at = now
        Ticket.objects.bulk_update(resolved, ["updated_at"])

        shipments = list(
            SupplyOrder.objects.filter(
                status__in=(OrderStatus.IN_TRANSIT, OrderStatus.AT_CUSTOMS)
            ).order_by("id")[:2]
        )
        for index, order in enumerate(shipments):
            order.expected_date = today - timedelta(days=2 + index * 3)
        SupplyOrder.objects.bulk_update(shipments, ["expected_date"])

        out.write(
            "present=on — financial dates rebased by "
            f"{delta.days} days to {today.isoformat()}; "
            f"{len(resolved)} tickets resolved today; "
            f"{len(shipments)} shipments overdue"
        )


# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------
def _owned_user_emails() -> set[str]:
    emails = {row["email"] for row in _fixture_fields("accounts", "users.json")}
    emails.update(row[0] for row in EXTRA_STAFF)
    emails.update(row[0] for row in CUSTOMER_LOGINS)
    return emails


def _owned_customer_emails() -> set[str]:
    emails = {row[2] for row in CUSTOMERS}
    emails.update(row["email"] for row in _fixture_fields("support", "customers_small.json"))
    return emails


def reset_demo_rows(stdout) -> None:
    """Delete every row this command owns, child tables first."""
    from accounts.models import User
    from automation.models import (
        AutomationRule,
        Campaign,
        FestivalEvent,
        NotificationJob,
        RecipientLog,
    )
    from finance.models import (
        Budget,
        Employee,
        Invoice,
        InvoiceLine,
        LedgerEntry,
        Payable,
        PayrollRun,
        Receivable,
    )
    from inventory.models import StockItem, StockMovement
    from sales.models import SalesOpportunity, StageEvent
    from supplychain.models import Supplier, SupplyOrder, SupplyOrderItem
    from support.models import Customer, Ticket, TicketMessage

    deleted = 0
    for model in (
        RecipientLog,
        NotificationJob,
        AutomationRule,
        Campaign,
        StageEvent,
        SalesOpportunity,
        TicketMessage,
        Ticket,
        Budget,
        PayrollRun,
        InvoiceLine,
        Invoice,
        Receivable,
        Payable,
        LedgerEntry,
        StockMovement,
        SupplyOrderItem,
        SupplyOrder,
        StockItem,
        Supplier,
        Employee,
        FestivalEvent,
    ):
        count, _ = model.objects.all().delete()
        deleted += count

    count, _ = Customer.objects.filter(
        email__in=_owned_customer_emails()
    ).delete()
    deleted += count
    count, _ = User.objects.filter(email__in=_owned_user_emails()).delete()
    deleted += count
    stdout.write(f"reset: deleted {deleted} demo rows (child tables first)")


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------
class Command(BaseCommand):
    help = (
        "Seed the deterministic Bangladesh B2B demo dataset "
        "(planning/04-demo-data-spec.md). --scale demo builds the presentation "
        "dataset and the golden DB; --scale minimal is the fast test scale."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete every row owned by the seeder, then rebuild the dataset.",
        )
        parser.add_argument(
            "--scale",
            choices=("minimal", "demo"),
            default="demo",
            help="minimal = fast test scale; demo = presentation scale (03 §2.6).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print the plan and write nothing.",
        )
        parser.add_argument(
            "--present",
            action="store_true",
            help=(
                "Rebase financial dates/statuses to today so aging buckets, "
                "overdue flags and 'this month' reports are presentation-ready "
                "regardless of when the demo is run. Use with --reset."
            ),
        )

    # -- output helpers -----------------------------------------------------
    def _print_plan(self, scale: str) -> None:
        index = SCALE_INDEX[scale]
        lines = [
            "",
            f"  #  {'model':<32} {'rows':>6}",
            f"---  {'-' * 32} {'-' * 6}",
        ]
        number = 0
        total = 0
        for label, rows in PLAN:
            lines.append(f"     [{label}]")
            for model, *counts in rows:
                optional = counts[2]
                rows_count = counts[0] if index == 1 else counts[1]
                number += 1
                total += rows_count
                marker = " †" if optional else ""
                lines.append(f"{number:>3}  {model + marker:<32} {rows_count:>6}")
        lines.append(f"---  {'-' * 32} {'-' * 6}")
        lines.append(f"     {'total rows':<32} {total:>6}")
        lines.append("")
        lines.append("† optional model (Tier 3 in 01 §4 / 03 §6).")
        lines.append(f"plan source: {SPEC_PATH} §3")
        lines.append(
            "reference fixtures this command loads: "
            + ("14 users · 30 customers · 50 SKUs · 10 suppliers · 12 employees · 14 festivals"
               if scale == "demo"
               else "5 users · 6 customers · 12 SKUs · 4 suppliers · 4 employees · 8 festivals")
        )
        self.stdout.write("\n".join(lines))

    def _print_credentials(self, users) -> None:
        self.stdout.write("")
        self.stdout.write(f"Demo credentials — password: {DEMO_PASSWORD}")
        self.stdout.write(f"  {'role':<12} {'email':<34} {'name'}")
        self.stdout.write(f"  {'-' * 12} {'-' * 34} {'-' * 24}")
        for user in users:
            self.stdout.write(
                f"  {user.role:<12} {user.email:<34} {user.name}"
            )

    def _print_counts(self) -> None:
        from accounts.models import User
        from automation.models import (
            AutomationRule,
            Campaign,
            FestivalEvent,
            NotificationJob,
            RecipientLog,
        )
        from finance.models import (
            Budget,
            Employee,
            Invoice,
            InvoiceLine,
            LedgerEntry,
            Payable,
            PayrollRun,
            Receivable,
        )
        from inventory.models import StockItem, StockMovement
        from sales.models import SalesOpportunity, StageEvent
        from supplychain.models import Supplier, SupplyOrder, SupplyOrderItem
        from support.models import Customer, Ticket, TicketMessage

        self.stdout.write("")
        self.stdout.write(f"  {'model':<34} {'rows':>5}")
        self.stdout.write(f"  {'-' * 34} {'-' * 5}")
        for model in (
            User, Customer, StockItem, Supplier, Employee, FestivalEvent,
            SupplyOrder, SupplyOrderItem, StockMovement, LedgerEntry, Payable,
            Receivable, Invoice, InvoiceLine, PayrollRun, Budget, Ticket,
            TicketMessage, SalesOpportunity, StageEvent, Campaign,
            NotificationJob, AutomationRule, RecipientLog,
        ):
            label = f"{model._meta.app_label}.{model.__name__}"
            self.stdout.write(f"  {label:<34} {model.objects.count():>5}")
        total = sum(model.objects.count() for model in (
            User, Customer, StockItem, Supplier, Employee, FestivalEvent,
            SupplyOrder, SupplyOrderItem, StockMovement, LedgerEntry, Payable,
            Receivable, Invoice, InvoiceLine, PayrollRun, Budget, Ticket,
            TicketMessage, SalesOpportunity, StageEvent, Campaign,
            NotificationJob, AutomationRule, RecipientLog,
        ))
        self.stdout.write(f"  {'TOTAL':<34} {total:>5}")

    # -- entry point --------------------------------------------------------
    def handle(self, *args, **options):
        scale = options["scale"]
        rng = random.Random(SEED)

        self.stdout.write("seed_demo — Bangladesh B2B demo data")
        self.stdout.write(
            f"spec={SPEC_PATH}  scale={scale}  seed={SEED}  "
            f"anchor={SEED_ANCHOR.isoformat()}  tz=Asia/Dhaka  currency=BDT"
        )
        self.stdout.write(
            f"rng=random.Random({SEED})  first_draw={rng.random():.8f}"
        )

        if options["dry_run"]:
            self.stdout.write("mode=DRY RUN (no rows written)")
            self.stdout.write(
                "reset=on — dry run: guarded no-op (0 rows deleted)"
                if options["reset"]
                else "reset=off"
            )
            self._print_plan(scale)
            return None

        self.stdout.write("mode=SEED (reference rows + generated volume)")
        self.stdout.write(
            "reset=on — demo rows will be deleted and rebuilt"
            if options["reset"]
            else "reset=off"
        )
        self._print_plan(scale)

        started = time.perf_counter()
        with transaction.atomic():
            if options["reset"]:
                reset_demo_rows(self.stdout)
                rebuild = True
            else:
                from support.models import Ticket

                rebuild = not Ticket.objects.exists()
                if not rebuild:
                    self.stdout.write(
                        "volume already present — reference rows will be "
                        "upserted; use --reset to rebuild the generated rows"
                    )
            seeder = _Seeder(scale, rng, self.stdout)
            if rebuild:
                seeder.run()
                if options.get("present"):
                    seeder.apply_presentation_rebase(self.stdout)
            else:
                # Reference-only refresh keeps the command non-destructive.
                seeder.seed_accounts()
                seeder.seed_customers()
                seeder.seed_employees()
                seeder.seed_suppliers()
                seeder.seed_stock()
                seeder.seed_festivals()
                if options.get("present"):
                    self.stdout.write(
                        "present=skipped (rebuild with --reset to rebase dates)"
                    )

        elapsed = time.perf_counter() - started
        self.stdout.write("")
        self.stdout.write(f"seeded at scale={scale} in {elapsed:.2f}s")
        self._print_counts()
        self._print_credentials(seeder.users)
        return None