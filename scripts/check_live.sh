#!/usr/bin/env bash
# Smoke test of the live site and the domain around it: headers, caching, redirects,
# status codes, certificate, DNS and mail records, and the Cloudflare settings that are
# not in this repository. Run after a deploy or on a schedule. The browser-level check
# (CSP violations, cookies, the video player) is in tests/live/.
#   bash scripts/check_live.sh [https://stanislavkazanov.com] [folder, dist]
#   The folder holds the published site: a checkout of the branch production, or dist/.
#   PAGES_PROJECT=stamixthereal-github-io   name of the Cloudflare Pages project
# Needs bash (3.2 is enough), curl and python3. Exits non-zero and prints what failed.
set -uo pipefail

SITE="${1:-https://stanislavkazanov.com}"
HOST="${SITE#https://}"
PAGES_PROJECT="${PAGES_PROJECT:-stamixthereal-github-io}"
FOLDER="$(cd "${2:-dist}" && pwd)" || exit 1
failed=0

ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; failed=1; }
note() { printf '  WARN  %s\n' "$1"; }
part() { printf '\n%s\n' "$1"; }
lower() { tr '[:upper:]' '[:lower:]' <<<"$1"; }

fetch_headers() { curl -sI --proto '=https,http' --max-time 20 "$1" | tr -d '\r'; }
status() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 "${@:2}" "$1"; }  # url [curl options]
expect() { # url expected_status label
  local got; got="$(status "$1")"
  if [ "$got" = "$2" ]; then ok "$3 ($got)"; else bad "$3: expected $2, got $got"; fi
}
header() { grep -i "^$1:" <<<"$2" | head -1 | cut -d' ' -f2-; }
# "Name: value" lines of one path rule in _headers.
repo_headers() {
  awk -v rule="$1" '
    /^[^[:space:]#]/ { sub(/[[:space:]]+$/, ""); inrule = ($0 == rule); next }
    inrule && /^[[:space:]]+[^![:space:]#]/ { sub(/^[[:space:]]+/, ""); print }' "$FOLDER/_headers"
}
# DNS over HTTPS (Google Public DNS, JSON API): the answers of one type, one per line.
dns() { # name type type_number
  curl -s --max-time 20 "https://dns.google/resolve?name=$1&type=$2" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
for answer in data.get("Answer", []):
    if answer.get("type") == int(sys.argv[1]):
        value = answer.get("data", "")
        print(value.replace("\" \"", "").strip("\"") if value.startswith("\"") else value)
' "$3"
}
dnssec_ok() { # "True" when the resolver validated the answer (DNSSEC)
  curl -s --max-time 20 "https://dns.google/resolve?name=$1&type=A" |
    python3 -c 'import json, sys; print(json.load(sys.stdin).get("AD", False))' 2>/dev/null
}

echo "Checking $SITE"

part "Security headers"
headers="$(fetch_headers "$SITE/")"
# Every header of the /* rule must be live with the same value (this catches a stale or
# unpublished _headers, and a setting in Cloudflare that says something else).
hsts=""
while IFS= read -r line; do
  name="${line%%:*}"
  want="${line#*: }"
  got="$(header "$name" "$headers")"
  if [ "$name" = "Strict-Transport-Security" ]; then hsts="$want"; fi
  if [ "$got" = "$want" ]; then ok "$name matches _headers"
  elif [ -z "$got" ]; then bad "$name is missing"
  else bad "$name differs from _headers: $got"; fi
done < <(repo_headers "/*")

# The privacy page says there are no cookies. Bot Fight Mode, for example, would add __cf_bm.
if grep -qi '^set-cookie:' <<<"$headers"; then
  bad "the home page sets a cookie: $(header set-cookie "$headers" | cut -d= -f1) (Bot Fight Mode or another Cloudflare feature?)"
else
  ok "no cookies"
fi

# Network Error Logging makes the browsers of visitors report connection problems to
# Cloudflare. The privacy page does not mention it, so it stays off (Network in Cloudflare).
if grep -qi '^nel:' <<<"$headers"; then bad "Network Error Logging is on"; else ok "no Network Error Logging"; fi

part "Status codes"
expect "$SITE/" 200 "home page"
expect "$SITE/privacy" 200 "/privacy"
for p in /robots.txt /sitemap.xml /llms.txt /.well-known/security.txt /.well-known/mta-sts.txt /og.jpg /favicon.svg /press/stanislav-kazanov-headshot.jpg; do
  expect "$SITE$p" 200 "$p"
done
expect "$SITE/this-page-does-not-exist" 404 "unknown page returns 404"
for p in /README.md /package.json /scripts/build.py /content/site.toml; do
  expect "$SITE$p" 404 "repository file $p is not published"
done

# Plain-text files carry UTF-8 (llms.txt has the name in Cyrillic).
for p in /llms.txt /.well-known/security.txt; do
  type="$(header content-type "$(fetch_headers "$SITE$p")")"
  if [[ "$(lower "$type")" =~ ^text/plain.*charset=utf-8 ]]; then ok "$p is text/plain; charset=utf-8"
  else bad "$p is served as '$type'"; fi
done

part "Caching"
cache_has() { # path text label
  local cc; cc="$(header cache-control "$(fetch_headers "$SITE$1")")"
  if grep -qi -- "$2" <<<"$cc"; then ok "$3"; else bad "$3: Cache-Control is '${cc:-none}' for $1"; fi
}
first() { (cd "$FOLDER" && find "$1" -name "$2" | sort | head -1); }
for file in "$(first css '*.css')" "$(first js '*.js')" "$(first fonts '*.woff2')" "$(first img '*.avif')"; do
  cache_has "/$file" immutable "/$file is cached for a year"
done
# An address that is not published yet must not be cached: otherwise a request for the next
# version of a file, before it is live, would keep the old answer for a year.
missing="$(fetch_headers "$SITE/css/site.0000000000.css")"
if grep -q '^HTTP/[0-9.]* 404' <<<"$missing" && grep -qi '^cache-control:.*no-store' <<<"$missing"; then
  ok "an unknown version of the stylesheet is a 404 that nobody caches"
else
  bad "an unknown version of the stylesheet should be a 404 with no-store, got: $(head -1 <<<"$missing") $(header cache-control "$missing")"
fi
cache_has /og.jpg "max-age=604800" "og.jpg is cached for a week"
# Early Hints: the fonts are announced in the Link header of the home page (public/_headers).
if grep -qi '^link:.*/fonts/instrument-serif\.[0-9a-f]*\.woff2' <<<"$headers"; then
  ok "the home page announces its fonts in Link headers (Early Hints)"
else
  bad "no font preloads in the Link header of the home page"
fi

part "Redirects"
# HSTS must also be on the www redirect: it comes from Cloudflare's edge, not from Pages,
# so it needs HSTS turned on for the zone.
www_headers="$(fetch_headers "https://www.$HOST/")"
www="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 20 "https://www.$HOST/")"
if [[ "$www" == "301 $SITE/" || "$www" == "308 $SITE/" ]]; then ok "www redirects to $SITE/"; else bad "www should 301 to $SITE/, got: $www"; fi
if [ "$(header strict-transport-security "$www_headers")" = "$hsts" ]; then
  ok "the www redirect sends the same HSTS header"
else
  bad "the www redirect should send '$hsts' (SSL/TLS > Edge Certificates > HSTS in Cloudflare)"
fi
for from in "http://$HOST/" "http://www.$HOST/"; do
  got="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 20 "$from")"
  if [[ "$got" =~ ^30[178]\ https:// ]]; then ok "$from redirects to https"; else bad "$from should redirect to https, got: $got"; fi
done

# The pages.dev copy must not compete with the real domain in search.
pd_headers="$(fetch_headers "https://$PAGES_PROJECT.pages.dev/")"
pd_status="$(head -1 <<<"$pd_headers" | awk '{print $2}')"
if [[ "$pd_status" =~ ^30[178]$ ]] && grep -qi "^location: $SITE" <<<"$pd_headers"; then
  ok "$PAGES_PROJECT.pages.dev redirects to $SITE"
else
  bad "$PAGES_PROJECT.pages.dev should redirect to $SITE (Bulk Redirects in Cloudflare), got status $pd_status"
fi

part "Crawlers"
robots="$(curl -s --max-time 20 "$SITE/robots.txt")"
if grep -q "^Sitemap: $SITE/sitemap.xml" <<<"$robots"; then ok "robots.txt names the sitemap"; else bad "robots.txt has no Sitemap line"; fi
if grep -qiE '^Disallow: /\s*$' <<<"$robots"; then
  bad "robots.txt blocks crawlers (Cloudflare managed robots.txt or AI Crawl Control?)"
else
  ok "robots.txt does not block crawlers"
fi
# robots.txt welcomes AI assistants; Cloudflare can still block them at the edge
# (AI Crawl Control, "Block AI bots"). A request with their user agent should get the page.
for bot in GPTBot ClaudeBot PerplexityBot OAI-SearchBot; do
  code="$(status "$SITE/" -A "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; $bot/1.0)")"
  if [ "$code" = "200" ]; then ok "$bot gets the page"; else bad "$bot gets $code (AI Crawl Control or Block AI bots in Cloudflare?)"; fi
done

part "Cloudflare features that rewrite the page"
# The CSP would block what they inject, and the privacy page does not mention any of it.
home="$(curl -s --max-time 20 "$SITE/")"
for pattern in 'cdn-cgi/l/email-protection:Email Obfuscation' \
               'cloudflare-static/rocket-loader:Rocket Loader' \
               'cdn-cgi/challenge-platform:Bot Fight Mode / JavaScript detections' \
               'cdn-cgi/zaraz:Zaraz'; do
  if grep -q "${pattern%%:*}" <<<"$home"; then bad "Cloudflare injects ${pattern#*:} into the page"; else ok "no ${pattern#*:}"; fi
done
beacons="$(grep -o 'static.cloudflareinsights.com/beacon' <<<"$home" | wc -l | tr -d ' ')"
if [ "$beacons" = "1" ]; then ok "one analytics beacon"; else bad "$beacons analytics beacons (automatic Web Analytics setup on top of the snippet?)"; fi
if [ "$home" = "$(cat "$FOLDER/index.html")" ]; then ok "the home page is served byte for byte as published"; else bad "the live home page differs from the published one (not deployed yet, or rewritten on the way)"; fi

part "Certificate"
cert="$(python3 - "$HOST" <<'PY' 2>&1
import socket, ssl, sys, time
host = sys.argv[1]
try:
    with socket.create_connection((host, 443), timeout=20) as raw:
        with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as tls:
            cert = tls.getpeercert()
            issuer = dict(x[0] for x in cert["issuer"]).get("organizationName", "?")
            print(int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // 86400), issuer, tls.version())
except Exception as e:
    print("error:", e)
PY
)"
days="${cert%% *}"
if [[ "$days" =~ ^[0-9]+$ ]] && [ "$days" -ge 14 ]; then ok "certificate valid for $days more days (${cert#* })"
elif [[ "$days" =~ ^[0-9]+$ ]]; then bad "certificate expires in $days days (${cert#* }); renewal may be blocked (CAA records?)"
else bad "could not read the certificate: $cert"; fi

# TLS 1.2 stays on: the link previews of LinkedIn and X fail without it. 1.1 is refused.
modern="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 --tls-max 1.2 "$SITE/")"
old="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 --tls-max 1.1 --ciphers 'DEFAULT@SECLEVEL=0' "$SITE/")"
if [ "$modern" = "200" ] && [ "$old" = "000" ]; then ok "TLS 1.2 works, TLS 1.1 is refused"
else bad "TLS 1.2 should answer 200 (got $modern) and TLS 1.1 nothing (got $old): Minimum TLS Version in Cloudflare should be 1.2"; fi

part "DNS and mail"
if [ "$(dnssec_ok "$HOST")" = "True" ]; then ok "DNSSEC validates"; else bad "DNSSEC is off or broken (DNS > Settings > DNSSEC in Cloudflare, then the DS record at the registrar)"; fi
caa="$(dns "$HOST" CAA 257)"
if grep -q 'issue' <<<"$caa"; then ok "CAA records limit who may issue certificates"; else note "no CAA records: any public CA may issue a certificate for $HOST"; fi

mx="$(dns "$HOST" MX 15)"
if grep -q 'mx\.cloudflare\.net' <<<"$mx"; then ok "MX records point to Cloudflare Email Routing"
else bad "no Cloudflare Email Routing MX records: mail to the address on the site would bounce"; fi

spf="$(dns "$HOST" TXT 16 | grep -i '^v=spf1' || true)"
spf_count="$(grep -c . <<<"$spf" || true)"
if [ "$spf_count" != "1" ]; then bad "$spf_count SPF records on $HOST (there must be exactly one)"
elif grep -qE '[+?]all' <<<"$spf"; then bad "SPF ends with +all or ?all, which protects nothing: $spf"
elif ! grep -qE '[-~]all' <<<"$spf"; then bad "SPF has no -all or ~all: $spf"
else ok "SPF: $spf"; fi

dmarc="$(dns "_dmarc.$HOST" TXT 16 | grep -i '^v=DMARC1' || true)"
policy="$(python3 -c '
import sys
tags = dict(t.strip().split("=", 1) for t in sys.argv[1].split(";") if "=" in t)
print(tags.get("p", "").strip().lower())' "$dmarc")"
case "$policy" in
  reject|quarantine) ok "DMARC p=$policy" ;;
  none) bad "DMARC p=none only monitors; use p=reject (or quarantine) so nobody can send mail as $HOST" ;;
  *) bad "no DMARC record at _dmarc.$HOST" ;;
esac

# MTA-STS (RFC 8461) makes other mail servers insist on TLS, TLS-RPT (RFC 8460) reports failures.
sts="$(dns "_mta-sts.$HOST" TXT 16 | grep '^v=STSv1' || true)"
sts_policy="$(curl -s --max-time 20 "https://mta-sts.$HOST/.well-known/mta-sts.txt")"
if [ -z "$sts" ]; then bad "no MTA-STS record at _mta-sts.$HOST"
elif [ "$sts_policy" != "$(cat "$FOLDER/.well-known/mta-sts.txt")" ]; then bad "https://mta-sts.$HOST/.well-known/mta-sts.txt does not serve the published policy"
else ok "MTA-STS: $(grep '^mode' <<<"$sts_policy")"; fi
# That host exists for the policy file only: everything else goes to the site.
sts_home="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 20 "https://mta-sts.$HOST/")"
if [ "$sts_home" = "301 $SITE/" ]; then ok "mta-sts.$HOST redirects to the site"
else bad "https://mta-sts.$HOST/ should 301 to $SITE/ (Rules > Redirect Rules), got: $sts_home"; fi
tlsrpt="$(dns "_smtp._tls.$HOST" TXT 16)"
if grep -q '^v=TLSRPTv1' <<<"$tlsrpt"; then ok "TLS-RPT record"; else bad "no TLS-RPT record at _smtp._tls.$HOST"; fi

part "HSTS preload list (left out on purpose: leaving it takes months)"
preload="$(curl -s --max-time 20 "https://hstspreload.org/api/v2/status?domain=$HOST" |
  python3 -c 'import json, sys; print(json.load(sys.stdin).get("status", "unknown"))' 2>/dev/null)"
case "$preload" in
  preloaded | pending) bad "$HOST was submitted to the HSTS preload list (status: $preload); see https://hstspreload.org/removal/" ;;
  unknown) ok "$HOST is not on the HSTS preload list" ;;
  *) note "the HSTS preload status could not be read (${preload:-no answer})" ;;
esac

echo
if [ "$failed" = 0 ]; then echo "All live checks passed."; else echo "Some live checks failed."; fi
exit $failed
