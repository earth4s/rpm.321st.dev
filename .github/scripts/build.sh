#!/usr/bin/env bash
set -euo pipefail

# Always start with an empty destination so removed packages cannot linger.
mkdir _site
mkdir _site/kavita
cp -a .nojekyll 404.html CNAME assets favicon.svg index.html packages wiki robots.txt sitemap.xml _site/
cp -a kavita/keys _site/kavita/
for path in stable kavita-stable.repo; do
  if [ -e "rpm-metadata/$path" ]; then
    cp -a "rpm-metadata/$path" _site/kavita/
  fi
done
# The website owns the key page and staged certificates. The builder owns live keys and history.
for path in RPM-GPG-KEY-321st FINGERPRINT SIGNING-FINGERPRINT archive; do
  if [ -e "rpm-metadata/keys/$path" ]; then
    cp -a "rpm-metadata/keys/$path" _site/kavita/keys/
  fi
done
python3 .github/scripts/public_keys.py
python3 .github/scripts/packages.py
if [ -d homepage-metadata ]; then
  python3 .github/scripts/homepage.py
fi
