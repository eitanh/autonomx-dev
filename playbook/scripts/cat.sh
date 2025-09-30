#!/usr/bin/env bash
set -euo pipefail
# Print the first arg exactly as-is (preserves newlines).
if [ "$#" -gt 0 ]; then
  printf "%s" "$1"
else
  cat
fi
