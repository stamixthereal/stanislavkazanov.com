#!/usr/bin/env bash
# Publishes the site that the checks have tested. Run by the deploy job in checks.yml, never
# by hand. It adds one commit with the contents of dist/ to the branch production, which is
# all that Cloudflare Pages builds. Nothing is committed to main.
#
# A rule of the repository lets production move only to a commit with the check "publish
# approved" from GitHub Actions. This script is what gives it: it uploads the commit under
# refs/candidates/production, marks it, then moves the branch. A push by hand has no such
# check and is refused, and no key or password has to be stored for that.
#   EXPECTED_TREE   fingerprint of the tested site (scripts/site_tree.sh, from the build job)
#   GH_TOKEN        token of the job (contents: write, checks: write)
#   REMOTE          push here instead of GitHub, without the check (for tests)
# Writes published=true|false to $GITHUB_OUTPUT.
set -euo pipefail

GITHUB="https://github.com/${GITHUB_REPOSITORY:-}"
REMOTE="${REMOTE:-$GITHUB.git}"
CANDIDATE="refs/candidates/production"
OUT="${GITHUB_OUTPUT:-/dev/null}"
head="$(git rev-parse HEAD)"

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
finish() { echo "$2"; echo "published=$1" >>"$OUT"; exit 0; }

approve() { # the check that the rule for production asks for
  [ "$REMOTE" = "$GITHUB.git" ] || return 0
  gh api --silent -X POST "repos/$GITHUB_REPOSITORY/check-runs" \
    -f name="publish approved" -f head_sha="$1" -f status=completed -f conclusion=success \
    -f details_url="$GITHUB/actions/runs/${GITHUB_RUN_ID:-}" \
    -f "output[title]=Tested and approved" \
    -f "output[summary]=Built from $head of main. All checks of this run passed."
}

[ "$(remote_sha main)" = "$head" ] || finish false "main has a newer commit; its own run publishes it."

tree="$(bash "$(dirname "$0")/site_tree.sh" dist)"
if [ "$tree" != "${EXPECTED_TREE:?}" ]; then
  echo "dist/ is not the site that was tested ($tree instead of $EXPECTED_TREE); nothing published."
  exit 1
fi

live="$(remote_sha production)"
parent=()
if [ -n "$live" ]; then
  git fetch --quiet --depth=1 "$REMOTE" refs/heads/production
  [ "$(git rev-parse "$live^{tree}")" != "$tree" ] || finish false "The site has not changed, nothing to publish."
  parent=(-p "$live")
fi

commit="$(git commit-tree "$tree" ${parent[@]+"${parent[@]}"} -m "Publish ${head:0:7}" -m "Built from commit $head of main.")"
git push --quiet "$REMOTE" "+$commit:$CANDIDATE"
approve "$commit"
for try in 1 2 3 4 5; do # GitHub may need a moment to see the new check
  if git push --quiet "$REMOTE" "$commit:refs/heads/production"; then
    git push --quiet "$REMOTE" ":$CANDIDATE" || true
    finish true "Published $head."
  fi
  [ "$try" = 5 ] || sleep "${RETRY_DELAY:-5}"
done
echo "GitHub refused the commit for production (see the messages above)."
exit 1
