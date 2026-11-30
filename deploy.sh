#!/usr/bin/env bash
# Deploy: push the committed `main` to both GitHub repos.
#
#   origin  = NUDelta/dialectical-search   (the lab's copy: v1-v7 history, private)
#   website = traviskim1/dialectical-search (what dialectical-search.streamlit.app is built from)
#
# The two repos have different histories, so `main` is pushed to origin as is, and the website
# gets one new commit on top of its own history with exactly the same files and message.
# Commit first; this refuses to run with uncommitted changes. Don't run it while people are
# using the app: Streamlit redeploys on every push to the website repo.
set -euo pipefail
cd "$(dirname "$0")"

if [ -n "$(git status --porcelain)" ]; then
  echo "Uncommitted changes; commit them first." >&2
  git status --short >&2
  exit 1
fi
[ "$(git branch --show-current)" = main ] || { echo "Not on main." >&2; exit 1; }

git push origin main

git fetch -q website
tree=$(git rev-parse 'main^{tree}')
if [ "$tree" = "$(git rev-parse 'website/main^{tree}')" ]; then
  echo "website already has these files."
  exit 0
fi
commit=$(git log -1 --format=%B main | git commit-tree "$tree" -p website/main)
git push website "$commit:refs/heads/main"
echo "Deployed $(git rev-parse --short main) to NUDelta and the website."
