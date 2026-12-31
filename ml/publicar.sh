#!/usr/bin/env bash
# Takes the data of the day to developer and then to main.
# If developer has unpublished code, only the data goes to main.
set -euo pipefail
ARCHIVOS=(data/colombia.csv data/colombia-resumen.json data/colombia-pasadas.json)
MENSAJE="Update the buildings of $(TZ=America/Bogota date +%F) (automatic)"

git config user.name "$(git log -1 --no-merges --format=%an)"
git config user.email "$(git log -1 --no-merges --format=%ae)"
if git diff --quiet -- "${ARCHIVOS[@]}"; then
  echo "No changes today."
  exit 0
fi
copia=$(mktemp -d)
cp "${ARCHIVOS[@]}" "$copia"
git checkout -q -- "${ARCHIVOS[@]}"

guardar() {
  for archivo in "${ARCHIVOS[@]}"; do cp "$copia/$(basename "$archivo")" "$archivo"; done
  git add "${ARCHIVOS[@]}"
  git diff --cached --quiet || git commit -q -m "$MENSAJE"
}

git fetch -q origin main developer
git checkout -q -B developer origin/developer
guardar
git push -q origin developer

git checkout -q -B main origin/main
if git diff --quiet main developer -- . ':!data'; then
  git merge -q --no-ff developer -m "Merge developer into main, data of the day"
else
  echo "developer has unpublished code: only the data goes to main."
  guardar
fi
git push -q origin main
