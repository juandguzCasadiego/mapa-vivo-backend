#!/usr/bin/env bash
# Lleva los datos del día a developer y después a main.
# Si developer tiene código sin publicar, a main solo pasan los datos.
set -euo pipefail
ARCHIVOS=(data/colombia.csv data/colombia-resumen.json data/colombia-pasadas.json)
MENSAJE="Actualiza los edificios del $(TZ=America/Bogota date +%F) (generado automáticamente)"

git config user.name "$(git log -1 --no-merges --format=%an)"
git config user.email "$(git log -1 --no-merges --format=%ae)"
if git diff --quiet -- "${ARCHIVOS[@]}"; then
  echo "Hoy no hubo cambios."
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
  git merge -q --no-ff developer -m "Integra developer en main, datos del día"
else
  echo "developer tiene código sin publicar: a main pasan solo los datos."
  guardar
fi
git push -q origin main
