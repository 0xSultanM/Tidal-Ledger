#!/usr/bin/env bash
# WP-0.5 — CSS/JS guard for the wave gate (03 §2.5 rule 8, §2.8 rule 3).
#
# Fails on:
#   1. inline `style="..."` attributes in templates/**/*.html
#   2. 6-digit hex colours in static/css/**/*.css outside app.css's :root block
#   3. template class names not defined in static/css (best effort: dynamic
#      template-built class strings and JS state classes are skipped)
#   4. alert() / confirm() in static/js/**.js
#
# Prints file:line for every violation and exits non-zero.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

failed=0
TMPDIR_GUARD="$(mktemp -d "${TMPDIR:-/tmp}/css-check.XXXXXX")"
trap 'rm -rf "$TMPDIR_GUARD"' EXIT

report_file() {
  printf 'FAIL: %s\n' "$1"
  sed 's/^/  /' "$2"
  failed=1
}

# ---------------------------------------------------------------------------
# 1. Inline style attributes
# ---------------------------------------------------------------------------
if [ -d templates ]; then
  if grep -rInE 'style[[:space:]]*=[[:space:]]*"' templates --include='*.html' \
      >"$TMPDIR_GUARD/style-hits" 2>/dev/null; then
    report_file "inline style= attributes are forbidden" "$TMPDIR_GUARD/style-hits"
  fi
fi

# ---------------------------------------------------------------------------
# 2. Raw hex colours outside app.css :root
# ---------------------------------------------------------------------------
find static/css -type f -name '*.css' 2>/dev/null | sort >"$TMPDIR_GUARD/css-files"

: >"$TMPDIR_GUARD/hex-hits"
if [ -s "$TMPDIR_GUARD/css-files" ]; then
  while IFS= read -r css; do
    # Hex is allowed only inside a `:root { ... }` token block. app.css is the
    # primary token file; components.css owns the badge palette in its own
    # `:root` block (03 §2.5 rule 1: tokens are the only source of truth).
    # Raw hex in any actual rule is a violation.
    awk '
      BEGIN { in_root = 0; depth = 0 }
      {
        opens = gsub(/\{/, "{")
        closes = gsub(/\}/, "}")
        if (in_root) {
          depth += opens - closes
          if (depth <= 0) in_root = 0
          next
        }
        if ($0 ~ /:root[[:space:]]*\{/) {
          in_root = 1
          depth = opens - closes
          if (depth <= 0) in_root = 0
          next
        }
        if ($0 ~ /#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]/)
          printf "%s:%d:%s\n", FILENAME, FNR, $0
      }
    ' "$css" >>"$TMPDIR_GUARD/hex-hits"
  done <"$TMPDIR_GUARD/css-files"

  if [ -s "$TMPDIR_GUARD/hex-hits" ]; then
    report_file "raw 6-digit hex colours outside a :root token block" "$TMPDIR_GUARD/hex-hits"
  fi
else
  echo "INFO: no static/css/*.css yet — skipping hex check (WP-0.2 owns tokens)."
fi

# ---------------------------------------------------------------------------
# 3. Template classes not defined in static/css (best effort)
# ---------------------------------------------------------------------------
find templates -type f -name '*.html' 2>/dev/null | sort >"$TMPDIR_GUARD/html-files"

if [ -s "$TMPDIR_GUARD/html-files" ] && [ -s "$TMPDIR_GUARD/css-files" ]; then
  # Defined class selectors across every stylesheet.
  while IFS= read -r css; do
    grep -oE '\.[A-Za-z_-][A-Za-z0-9_-]*' "$css" 2>/dev/null || true
  done <"$TMPDIR_GUARD/css-files" | sed 's/^\.//' | sort -u >"$TMPDIR_GUARD/defined.txt"

  # Classes used in markup. Dynamic Django-template fragments are filtered by
  # the strict token regex below (no { } % $ ( ) | in a valid token).
  : >"$TMPDIR_GUARD/used-raw.txt"
  while IFS= read -r html; do
    grep -oE 'class="[^"]*"' "$html" 2>/dev/null \
      | sed -E 's/^class="//; s/"$//' >>"$TMPDIR_GUARD/used-raw.txt" || true
    grep -oE "class='[^']*'" "$html" 2>/dev/null \
      | sed -E "s/^class='//; s/'\$//" >>"$TMPDIR_GUARD/used-raw.txt" || true
  done <"$TMPDIR_GUARD/html-files"

  # Strip Django template tags before tokenising, so `{% if %}` / `{{ var }}`
  # fragments inside class attributes are not treated as class names.
  sed -E 's/\{%[^%]*%\}//g; s/\{\{[^}]*\}\}//g' \
    "$TMPDIR_GUARD/used-raw.txt" >"$TMPDIR_GUARD/used-clean.txt"

  tr '[:space:]' '\n' <"$TMPDIR_GUARD/used-clean.txt" \
    | grep -E '^[A-Za-z][A-Za-z0-9_-]*[A-Za-z0-9_]$' \
    | grep -vE '^(is-|js-|has-)' \
    | sort -u >"$TMPDIR_GUARD/used.txt"

  # State classes toggled by JS and a few universal utilities.
  cat >"$TMPDIR_GUARD/allow.txt" <<'EOF'
active
dirty
disabled
error
focused
hidden
hide-mobile
loading
no-js
open
selected
success
visible
EOF
  sort -o "$TMPDIR_GUARD/allow.txt" "$TMPDIR_GUARD/allow.txt"

  comm -23 "$TMPDIR_GUARD/used.txt" "$TMPDIR_GUARD/defined.txt" \
    | comm -23 - "$TMPDIR_GUARD/allow.txt" >"$TMPDIR_GUARD/missing.txt"

  : >"$TMPDIR_GUARD/class-hits"
  while IFS= read -r cls; do
    [ -n "$cls" ] || continue
    # Match the class token inside a class attribute (substring is acceptable:
    # this is a best-effort report, the class was already found to be missing).
    grep -rnE "class=[\"'][^\"']*${cls}[^\"']*[\"']" \
      templates --include='*.html' 2>/dev/null \
      | while IFS= read -r hit; do
          file="${hit%%:*}"
          rest="${hit#*:}"
          line="${rest%%:*}"
          printf '%s:%s: class .%s is not defined in static/css\n' \
            "$file" "$line" "$cls"
        done >>"$TMPDIR_GUARD/class-hits" || true
  done <"$TMPDIR_GUARD/missing.txt"

  if [ -s "$TMPDIR_GUARD/class-hits" ]; then
    sort -u "$TMPDIR_GUARD/class-hits" -o "$TMPDIR_GUARD/class-hits"
    report_file "template classes missing from static/css (best effort)" \
      "$TMPDIR_GUARD/class-hits"
  fi
elif [ -s "$TMPDIR_GUARD/html-files" ] && [ ! -s "$TMPDIR_GUARD/css-files" ]; then
  echo "INFO: no static/css/*.css yet — skipping class-name check (WP-0.2/WP-0.3)."
fi

# ---------------------------------------------------------------------------
# 4. No alert() / confirm()
# ---------------------------------------------------------------------------
if [ -d static/js ]; then
  if grep -rnE '(^|[^A-Za-z0-9_])(alert|confirm)[[:space:]]*\(' static/js \
      --include='*.js' --exclude='*.min.js' >"$TMPDIR_GUARD/js-hits" 2>/dev/null; then
    report_file "alert()/confirm() are forbidden (use .modal/.toast)" \
      "$TMPDIR_GUARD/js-hits"
  fi
else
  echo "INFO: no static/js yet — skipping alert()/confirm() check (WP-0.4)."
fi

# ---------------------------------------------------------------------------
if [ "$failed" -ne 0 ]; then
  printf '\nCSS CHECK FAILED\n'
  exit 1
fi

printf '\nCSS CHECK OK\n'