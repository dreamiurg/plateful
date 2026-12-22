#!/bin/sh
# Assemble the static site in web/_site: the page, its worker and glue, and plateful as plateful.whl
# (a fixed name, so nothing needs a bump when the version changes).
set -eu
cd "$(dirname "$0")/.."
npm ci --prefix web --ignore-scripts --no-audit --no-fund
rm -rf web/_site
uv build --wheel --out-dir web/_site/wheel
mv web/_site/wheel/plateful-*.whl web/_site/plateful.whl
rm -r web/_site/wheel
cp web/index.html web/estimates.mjs web/worker.js web/viewer.js web/plateful_web.py web/plateful-preview.jpg web/favicon.svg web/sitemap.xml docs/images/demo-three-way.gif web/_site/
cp -R web/demo web/_site/
mkdir web/_site/three web/_site/icons
cp web/node_modules/three/build/three.core.min.js web/node_modules/three/build/three.module.min.js web/node_modules/three/examples/jsm/controls/OrbitControls.js web/node_modules/three/LICENSE web/_site/three/
cp web/node_modules/bootstrap-icons/LICENSE web/_site/icons/
for icon in arrow-right arrow-repeat box box-arrow-up-right folder2-open file-earmark fullscreen sun moon; do
  cp "web/node_modules/bootstrap-icons/icons/$icon.svg" web/_site/icons/
done
cp -R web/fonts web/_site/fonts
cp -R web/brands web/_site/brands
cp -R web/about web/_site/about
# the Welcome page's live animation; without it the page shows the GIF
if [ -f docs/images/demo-three-way.json ]; then cp docs/images/demo-three-way.json web/_site/; fi
# the page asks for worker.js?v=<commit> and the worker passes the same ?v= on, so a browser that cached the files
# of an earlier deploy (Pages allows 10 minutes) never mixes them with a new page
v=$(git rev-parse --short HEAD 2>/dev/null || date +%s)
sed -i.bak "s/__VERSION__/$v/g" web/_site/index.html && rm web/_site/index.html.bak
