#!/bin/sh
# Assemble the static site in web/_site: the page, its worker and glue, and plateful as plateful.whl
# (a fixed name, so nothing needs a bump when the version changes).
set -eu
cd "$(dirname "$0")/.."
rm -rf web/_site
uv build --wheel --out-dir web/_site/wheel
mv web/_site/wheel/plateful-*.whl web/_site/plateful.whl
rm -r web/_site/wheel
cp web/index.html web/worker.js web/plateful_web.py docs/images/demo-three-way.gif web/_site/
# the page asks for worker.js?v=<commit> and the worker passes the same ?v= on, so a browser that cached the files
# of an earlier deploy (Pages allows 10 minutes) never mixes them with a new page
v=$(git rev-parse --short HEAD 2>/dev/null || date +%s)
sed -i.bak "s/__VERSION__/$v/" web/_site/index.html && rm web/_site/index.html.bak
