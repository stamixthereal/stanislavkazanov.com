#!/usr/bin/env bash
# Waits until the live site serves the files of this checkout, so the checks that
# follow test the new deployment and not the one before it. Exits non-zero when the
# site still differs after the timeout, and names the files that differ: either the
# deployment did not happen, or something on the way rewrites them.
#   bash scripts/wait_for_deploy.sh [https://stanislavkazanov.com] [timeout in seconds, 600]
set -uo pipefail

SITE="${1:-https://stanislavkazanov.com}"
TIMEOUT="${2:-600}"
PUBLIC="$(cd "$(dirname "$0")/../public" && pwd)"
# URL path on the site and the file in public/ it must match. index.html carries the
# ?v= versions of the stylesheet and the script, so it also stands for those.
PAIRS="/:index.html /privacy:privacy.html /llms.txt:llms.txt /robots.txt:robots.txt /sitemap.xml:sitemap.xml /.well-known/security.txt:.well-known/security.txt"

sha() { if command -v sha256sum >/dev/null; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi; }

differing() {
  local pair path file live want
  for pair in $PAIRS; do
    path="${pair%%:*}"
    file="${pair#*:}"
    want="$(sha <"$PUBLIC/$file")"
    live="$(curl -s --max-time 20 -H 'Cache-Control: no-cache' "$SITE$path" | sha)"
    [ "$live" = "$want" ] || printf '%s ' "$path"
  done
}

start="$(date +%s)"
while :; do
  left="$(differing)"
  if [ -z "$left" ]; then
    echo "The live site serves this commit ($(($(date +%s) - start)) s)."
    exit 0
  fi
  if [ $(($(date +%s) - start)) -ge "$TIMEOUT" ]; then
    echo "After $TIMEOUT s the live site still differs from this commit in: $left"
    echo "Either the deployment did not run (Cloudflare Pages > Deployments), or a Cloudflare feature rewrites these files."
    exit 1
  fi
  echo "Waiting for the deployment; differs in: $left"
  sleep 15
done
