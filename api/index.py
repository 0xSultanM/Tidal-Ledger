"""Vercel Python entrypoint (01 §2.12).

Vercel loads ``app`` from ``api/index.py``. Django is WSGI; the serverless
function contract is ASGI-style, so ``a2wsgi.WSGIMiddleware`` bridges the two
without changing a single view. ``config.settings_prod`` is selected here —
never rely on the development default in a deployed function.
"""

from __future__ import annotations

import os

# Force production settings: Vercel's Django preset may export the module it
# found in manage.py (config.settings), which is the SQLite dev config.
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_prod"

from a2wsgi import WSGIMiddleware  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402

application = WSGIMiddleware(get_wsgi_application())
app = application