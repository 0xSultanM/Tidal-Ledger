"""WP-5.2 — static CSS/template contract for the design system.

These assertions protect the visual-QA fixes that cannot be exercised from a
Django view test: token-only colours, the dot+text badge contract, the
table→card ``data-label`` hook, the 44px tap token, input font sizes, and the
ban on native ``alert()`` / ``confirm()``. The Playwright sweep checks the
rendered geometry; this file keeps the source honest.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)
CSS_DIR = BASE_DIR / "static" / "css"
TEMPLATES_DIR = BASE_DIR / "templates"
PARTIALS_DIR = TEMPLATES_DIR / "partials"

# Raw hex is only legal inside a `:root { ... }` token block.
HEX_RE = re.compile(r"(?<![0-9A-Za-z_-])#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


def css_files():
    return sorted(CSS_DIR.rglob("*.css"))


def strip_root_blocks(text):
    """Return CSS with every ``:root { ... }`` block removed (nested braces ok)."""
    kept = []
    depth = 0
    in_root = False
    for line in text.splitlines():
        if in_root:
            depth += line.count("{") - line.count("}")
            if depth <= 0:
                in_root = False
            continue
        if re.search(r":root\s*\{", line):
            in_root = True
            depth = line.count("{") - line.count("}")
            if depth <= 0:
                in_root = False
            continue
        kept.append(line)
    return "\n".join(kept)


def rule_body(css, selector):
    """Best-effort body of the first rule whose selector list ends with selector."""
    pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
    match = re.search(pattern, css)
    return match.group(1) if match else ""


class CssTokenContractTests(SimpleTestCase):
    """No feature rule may invent a colour or an override outside the tokens."""

    def test_no_hex_outside_root_in_any_stylesheet(self):
        offending = []
        for path in css_files():
            css = strip_root_blocks(path.read_text(encoding="utf-8"))
            for lineno, line in enumerate(css.splitlines(), start=1):
                if HEX_RE.search(line):
                    offending.append(f"{path.relative_to(BASE_DIR)}:{lineno}: {line.strip()}")
        self.assertEqual(offending, [], "raw hex colours outside a :root token block")

    def test_no_important_anywhere(self):
        offending = [
            str(path.relative_to(BASE_DIR))
            for path in css_files()
            if "!important" in path.read_text(encoding="utf-8")
        ]
        self.assertEqual(offending, [], "!important is forbidden; fix specificity instead")

    def test_no_inline_styles_in_templates(self):
        offending = []
        for path in sorted(TEMPLATES_DIR.rglob("*.html")):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if re.search(r"style\s*=\s*[\"']", line):
                    offending.append(f"{path.relative_to(BASE_DIR)}:{lineno}")
        self.assertEqual(offending, [], "inline style= attributes are forbidden")


class BadgeContractTests(SimpleTestCase):
    """Every status is dot + text, never colour-only (02 §4.4)."""

    def test_badge_partial_pairs_dot_with_text_label(self):
        html = (PARTIALS_DIR / "_badge.html").read_text(encoding="utf-8")
        self.assertIn('class="badge__dot"', html)
        self.assertIn('class="badge__label"', html)
        self.assertIn('aria-hidden="true"', html)
        # The dot is decorative; the label is the accessible text.
        self.assertLess(html.index("badge__dot"), html.index("badge__label"))
        self.assertIn("{{ value|dot_label }}", html)

    def test_badge_partial_maps_enum_to_a_colour_class(self):
        html = (PARTIALS_DIR / "_badge.html").read_text(encoding="utf-8")
        self.assertIn("{{ value|badge_class }}", html)
        self.assertNotRegex(html, r"badge__dot[^>]*>\s*</span>\s*$")


class TableContractTests(SimpleTestCase):
    """The shared table partial must emit a card label on every cell."""

    def test_table_partial_emits_data_label_on_every_td(self):
        raw = (PARTIALS_DIR / "_table.html").read_text(encoding="utf-8")
        html = re.sub(r"{%\s*comment\s*%}.*?{%\s*endcomment\s*%}", "", raw, flags=re.S)
        tds = re.findall(r"<td\b[^>]*>", html)
        self.assertGreaterEqual(len(tds), 2)
        for tag in tds:
            with self.subTest(tag=tag[:80]):
                self.assertIn("data-label=", tag)
        self.assertIn('data-label="{{ col.label }}"', html)

    def test_table_partial_reflows_to_cards_below_768(self):
        css = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        base = css.split("@media (min-width: 768px)")[0]
        self.assertIn(".table tr", base)
        self.assertIn("display: block", base)
        self.assertIn("td::before", base)
        self.assertIn("content: attr(data-label)", base)


class TapAndInputContractTests(SimpleTestCase):
    """02 §3.5/§5: 44px tap token and ≥16px inputs (iOS zoom guard)."""

    def test_tap_token_is_44px_and_referenced_by_components(self):
        app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
        components = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        self.assertRegex(app_css, r"--tap:\s*44px\s*;")
        for selector in (".btn", ".chip", ".nav__item", ".bottom-nav__item"):
            with self.subTest(selector=selector):
                self.assertIn("var(--tap)", rule_body(app_css + components, selector))
        self.assertGreaterEqual(components.count("var(--tap)"), 10)

    def test_form_inputs_use_16px_text(self):
        app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
        components = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        self.assertRegex(app_css, r"--text-base:\s*16px\s*;")

        base_inputs = rule_body(app_css, "textarea")
        self.assertIn("font-size: var(--text-base)", base_inputs)
        field_inputs = rule_body(components, ".field textarea")
        self.assertIn("font-size: var(--text-base)", field_inputs)
        filters_input = rule_body(components, ".filters__search-input")
        self.assertIn("font-size: var(--text-base)", filters_input)

    def test_no_input_rule_shrinks_text_below_16px(self):
        pattern = re.compile(r"(input|select|textarea)[^{}]*\{([^}]*)\}", re.IGNORECASE)
        offending = []
        for path in css_files():
            for match in pattern.finditer(path.read_text(encoding="utf-8")):
                body = match.group(2)
                for size in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", body):
                    if float(size) < 16:
                        offending.append(f"{path.relative_to(BASE_DIR)}: {float(size)}px")
        self.assertEqual(offending, [], "inputs must never render below 16px")


class NoNativeDialogTests(SimpleTestCase):
    """02 §4.8: use .modal/.toast, never browser alert()/confirm()."""

    def test_templates_do_not_call_alert_or_confirm(self):
        offending = []
        pattern = re.compile(r"(?<![A-Za-z0-9_])(alert|confirm)\s*\(")
        for path in sorted(TEMPLATES_DIR.rglob("*.html")):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if pattern.search(line):
                    offending.append(f"{path.relative_to(BASE_DIR)}:{lineno}")
        self.assertEqual(offending, [], "alert()/confirm() are forbidden")


class MotionAndFocusContractTests(SimpleTestCase):
    """Focus rings and skeleton states are part of the visual QA acceptance."""

    def test_focus_visible_ring_is_defined(self):
        app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
        components = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        self.assertIn(":focus-visible", app_css)
        self.assertIn("outline: 2px solid var(--accent)", app_css)
        self.assertIn(".btn:focus-visible", components)

    def test_skeleton_shimmer_respects_reduced_motion(self):
        components = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        self.assertIn(".skeleton__bar", components)
        self.assertIn("@keyframes skeleton-shimmer", components)
        reduced = components.split("prefers-reduced-motion: reduce", 1)[1]
        self.assertIn("animation: none", reduced)