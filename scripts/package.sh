#!/bin/bash
# Build the plugin package msta-<version>.zip (for plugins.qgis.org) from the current commit.
# Tests, CI, build scripts and Sphinx sources are left out (EXCLUDE below).
# They are not marked export-ignore in .gitattributes: actions/checkout downloads the
# repository as an archive when git is missing (QGIS Docker images), which would drop the tests.
# Usage, from the plugin folder: scripts/package.sh [output folder]
set -e
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^version=//p' metadata.txt)
OUT=${1:-.}
EXCLUDE=(.github test scripts help Makefile pb_tool.cfg plugin_upload.py pylintrc
         README.txt README.html .gitignore)
if [ -n "$(git status --porcelain)" ]; then
  echo "Warning: uncommitted changes are not in the package" >&2
fi
# Translations: compile the .ts files if lrelease is available (the .qm files are committed)
if command -v lrelease >/dev/null 2>&1; then
  for ts in i18n/*.ts; do lrelease -silent "$ts" -qm "${ts%.ts}.qm"; done
  if [ -n "$(git status --porcelain i18n)" ]; then
    echo "Warning: the compiled translations changed, commit i18n/*.qm before packaging" >&2
  fi
fi
PATHSPEC=(.)
for e in "${EXCLUDE[@]}"; do PATHSPEC+=(":(exclude)$e"); done
git archive --format=zip --prefix=msta/ -o "$OUT/msta-$VERSION.zip" HEAD -- "${PATHSPEC[@]}"
echo "$OUT/msta-$VERSION.zip"
