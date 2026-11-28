#!/bin/sh
# Assemble the static site in web/_site: the page, its worker and glue, and plateful as plateful.whl
# (a fixed name, so nothing needs a bump when the version changes).
set -eu
cd "$(dirname "$0")/.."
rm -rf web/_site
uv build --wheel --out-dir web/_site/wheel
mv web/_site/wheel/plateful-*.whl web/_site/plateful.whl
rm -r web/_site/wheel
cp web/index.html web/worker.js web/plateful_web.py web/_site/
