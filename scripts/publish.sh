#!/usr/bin/env bash
# Publishes the checked commit. Run by the deploy job in checks.yml, never by hand.
#
#   main        the whole repository. release.py has already set versions and dates in
#               this checkout; what it changed is committed to main.
#   production  only the contents of public/, one commit per publication. Cloudflare
#               Pages builds this branch and nothing else, so it never sees the tests,
#               the scripts or package.json, and nothing but the site can go online.
#
# Both branches move in one atomic push, never with force. When the site is the same as
# the published one (a change to the README, for example), production does not move.
#   GH_TOKEN   token of the job
#   REMOTE     push here instead of GitHub (for tests)
# Writes sha=<commit of main> and published=true|false to $GITHUB_OUTPUT.
set -euo pipefail

REMOTE="${REMOTE:-https://github.com/${GITHUB_REPOSITORY:-}.git}"
OUT="${GITHUB_OUTPUT:-/dev/null}"
base="$(git rev-parse HEAD)"

export GIT_AUTHOR_NAME="github-actions[bot]" GIT_COMMITTER_NAME="github-actions[bot]"
export GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com"
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

# The token goes to git through the environment, so it is in no command line and no file.
if [ -n "${GH_TOKEN:-}" ]; then
  auth="$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')"
  echo "::add-mask::$auth"
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="http.https://github.com/.extraheader"
  export GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $auth"
fi

remote_sha() { git ls-remote "$REMOTE" "refs/heads/$1" | cut -f1; }
done_with() { printf 'sha=%s\npublished=%s\n' "$(git rev-parse HEAD)" "$1" >>"$OUT"; }

if [ "$(remote_sha main)" != "$base" ]; then
  echo "main has a newer commit; its own run publishes it."
  done_with false
  exit 0
fi

# Only files that release.py writes may be in this commit.
allowed='^(public/[a-z0-9-]+\.html|public/sitemap\.xml|public/llms\.txt|public/\.well-known/security\.txt|scripts/release-fingerprint\.txt)$'
changed="$(git status --porcelain | cut -c4-)"
if [ -n "$changed" ]; then
  if grep -qvE "$allowed" <<<"$changed"; then
    echo "Unexpected changes, nothing published:"
    grep -vE "$allowed" <<<"$changed"
    exit 1
  fi
  git add --update
  git commit --quiet -m "Update versions and dates"
fi
head="$(git rev-parse HEAD)"

refs=()
[ "$head" = "$base" ] || refs+=("$head:refs/heads/main")

published=false
site="$(git rev-parse "$head:public")"
live="$(remote_sha production)"
parent=()
if [ -n "$live" ]; then
  git fetch --quiet --depth=1 "$REMOTE" refs/heads/production
  parent=(-p "$live")
fi
if [ -z "$live" ] || [ "$(git rev-parse "$live^{tree}")" != "$site" ]; then
  commit="$(git commit-tree "$site" ${parent[@]+"${parent[@]}"} -m "Publish ${head:0:7}" -m "Contents of public/ at commit $head of main.")"
  refs+=("$commit:refs/heads/production")
  published=true
fi

if [ "${#refs[@]}" -gt 0 ]; then
  git push --quiet --atomic "$REMOTE" "${refs[@]}"
fi
if [ "$published" = true ]; then echo "Published $head."; else echo "The site has not changed, nothing to publish."; fi
done_with "$published"
