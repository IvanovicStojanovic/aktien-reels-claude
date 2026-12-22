#!/usr/bin/env bash
# Speichert Status-Aenderungen (Queue, Entwuerfe, Historie) zurueck ins Repo.
set -e
git config user.name "aktien-reels-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for d in queue drafts done failed state proben antworten; do [ -e "$d" ] && git add -A "$d"; done
if git diff --cached --quiet; then echo "Nichts zu speichern"; exit 0; fi
git commit -q -m "$1"
for i in 1 2 3; do
  if git pull -q --rebase && git push -q; then exit 0; fi
  sleep 5
done
exit 1
