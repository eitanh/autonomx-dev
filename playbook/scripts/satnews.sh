#!/usr/bin/env bash
set -euo pipefail

QUERY=${1:-satellite}
LIMIT=${2:-15}

# urlencode via jq
urlencode() { jq -rn --arg s "$1" '$s|@uri'; }

Q=$(urlencode "$QUERY")
URL="https://news.google.com/rss/search?q=${Q}&hl=en-US&gl=US&ceid=US:en"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36"

TMP_XML="$(mktemp)"
HTTP_CODE=$(curl -A "$UA" -H 'Accept: application/rss+xml,text/xml;q=0.9,*/*;q=0.8' \
  -sS -w '%{http_code}' -o "$TMP_XML" "$URL" || true)

# Basic checks
if [ ! -s "$TMP_XML" ]; then
  echo "ERR: empty response from Google News ($URL)" >&2
  exit 1
fi
if [ "$HTTP_CODE" != "200" ]; then
  echo "ERR: HTTP $HTTP_CODE from Google News ($URL)" >&2
  head -n 80 "$TMP_XML" >&2
  exit 1
fi

# Put tag boundaries on their own lines for simpler matching
# BusyBox-safe tools only
sed 's/></>\n</g' "$TMP_XML" |
  # Keep only lines within <item>…</item> blocks
  sed -n '/<item>/,/<\/item>/p' |
  # Extract titles (handles plain and CDATA)
  sed -n 's/.*<title>\(<!\[CDATA\[\)\{0,1\}\([^<]*\)\(\]\]>\)\{0,1\}<\/title>.*/\2/p' |
  # Trim CRs and empty lines
  sed 's/\r//g;/^[[:space:]]*$/d' |
  # De-duplicate consecutive duplicates
  awk '!seen[$0]++' |
  # Limit output
  head -n "$LIMIT"

