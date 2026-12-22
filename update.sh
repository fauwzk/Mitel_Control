#!/bin/bash
# Met à jour l'application depuis GitHub, sur le FreePBX (module) comme sur l'hôte Docker.
#   ./update.sh           récupère la dernière version et l'installe
#   ./update.sh --local   installe la version présente dans ce dossier, sans git pull
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ "${1:-}" != "--local" ]; then
    git pull --ff-only
    exec ./update.sh --local   # le script lui-même a pu changer
fi

if ! command -v fwconsole >/dev/null; then
    docker compose up -d --build
    exit
fi

[ "$(id -u)" -eq 0 ] || { echo "À lancer en root sur le FreePBX." >&2; exit 1; }
src=freepbx/mitelconfig
dest=/var/www/html/admin/modules/mitelconfig

# Rien n'est installé si un fichier PHP est invalide ou si les résultats diffèrent de la version Docker
find "$src" -name '*.php' -print0 | while IFS= read -r -d '' f; do php -l "$f" >/dev/null; done
php tests/compat.php

rsync -a --delete --chown=asterisk:asterisk --chmod=D755,F644 "$src/" "$dest/"
bash freepbx/sign.sh
fwconsole ma install mitelconfig
fwconsole reload
