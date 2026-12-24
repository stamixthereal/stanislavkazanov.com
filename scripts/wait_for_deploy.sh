#!/usr/bin/env bash
# Waits until the live site serves the files of a folder, so the checks that follow test the
# new deployment and not the one before it. Exits non-zero when the site still differs after
# the timeout, and names the files that differ: either the deployment did not happen, or
# something on the way rewrites them. Images and fonts are left out: the pages name them by hash.
#   bash scripts/wait_for_deploy.sh [folder, dist] [https://stanislavkazanov.com] [seconds, 600]
set -uo pipefail

FOLDER="$(cd "${1:-dist}" && pwd)"
SITE="${2:-https://stanislavkazanov.com}"
TIMEOUT="${3:-600}"

sha() { if command -v sha256sum >/dev/null; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi; }

differing() {
  local file path
  while IFS= read -r file; do
    path="/${file#./}"
    case "$path" in
      /404.html) continue ;; # answers under any other address, with status 404
      /index.html) path="/" ;;
      *.html) path="${path%.html}" ;;
    esac
    [ "$(curl -s --max-time 20 -H 'Cache-Control: no-cache' "$SITE$path" | sha)" = "$(sha <"$FOLDER/$file")" ] || printf '%s ' "$path"
  done < <(cd "$FOLDER" && find . -type f \( -name '*.html' -o -name '*.txt' -o -name '*.xml' -o -name '*.css' -o -name '*.js' \) | sort)
}

start="$(date +%s)"
while :; do
  left="$(differing)"
  if [ -z "$left" ]; then
    echo "The live site serves this version ($(($(date +%s) - start)) s)."
    exit 0
  fi
  if [ $(($(date +%s) - start)) -ge "$TIMEOUT" ]; then
    echo "After $TIMEOUT s the live site still differs from this version in: $left"
    echo "Either the deployment did not run (Cloudflare Pages > Deployments), or a Cloudflare feature rewrites these files."
    exit 1
  fi
  echo "Waiting for the deployment; differs in: $left"
  sleep 15
done
