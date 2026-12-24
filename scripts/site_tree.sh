#!/usr/bin/env bash
# Prints the git tree hash of a folder: one fingerprint for the names and the contents of all
# its files. The build job records it, the deploy job publishes only a site that still has it.
#   bash scripts/site_tree.sh dist
set -euo pipefail

folder="$(cd "$1" && pwd)"
GIT_DIR="$(git rev-parse --absolute-git-dir)"
GIT_INDEX_FILE="$(mktemp -u)"
export GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE="$folder"
cd "$folder"
git -c core.autocrlf=false -c core.fileMode=false add --all --force .
git write-tree
rm -f "$GIT_INDEX_FILE"
