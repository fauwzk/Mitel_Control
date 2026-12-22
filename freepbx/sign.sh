#!/bin/bash
# Signe localement le module installé (mécanisme « local » de FreePBX, comme sign.php --local).
#
# La signature ne vaut que pour ce module et ce serveur : la liste des empreintes est dans
# /etc/freepbx.secure, modifiable par root seul, et la clé n'est pas déclarée de confiance.
# FreePBX continue de signaler toute modification des fichiers du module.
set -euo pipefail
umask 022

module=mitelconfig
dest=/var/www/html/admin/modules/$module
secure=/etc/freepbx.secure
keyhome=/root/.mitelconfig-gpg
webuser=asterisk
webhome=$(getent passwd "$webuser" | cut -d: -f6)

[ ! -L "$secure" ] || { echo "$secure est un lien : signature refusée." >&2; exit 1; }
mkdir -p "$secure"
mkdir -p -m 700 "$keyhome"

gpg=(gpg --homedir "$keyhome" --batch --quiet)
fingerprint() { "${gpg[@]}" --with-colons --list-secret-keys 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }'; }
key=$(fingerprint || true)
if [ -z "$key" ]; then
    "${gpg[@]}" --passphrase '' --quick-generate-key "Mitel Config Manager (local $(hostname))" ed25519 sign never
    key=$(fingerprint)
fi
# FreePBX vérifie avec le trousseau de l'utilisateur web : il lui faut la clé publique
"${gpg[@]}" --export "$key" | runuser -u "$webuser" -- gpg --homedir "$webhome/.gnupg" --batch --quiet --import

header() { printf '[config]\nversion=2\nhash=sha256\nsignedwith=%s\nsignedby=sign.sh\nrepo=%s\ntype=local\n[hashes]\n' "$key" "$1"; }
sign() { "${gpg[@]}" --yes --default-key "$key" --output "$1" --clearsign; }

rm -f "$dest/module.sig" "$secure/$module.sig"
{
    header manual
    (cd "$dest" && find . -type f -not -path '*/.*' -printf '%P\n' | sort | while IFS= read -r f; do
        printf '%s = %s\n' "$f" "$(sha256sum "$f" | cut -d' ' -f1)"
    done)
} | sign "$secure/$module.sig"
{ header local; printf '%s.sig = %s\n' "$module" "$(sha256sum "$secure/$module.sig" | cut -d' ' -f1)"; } | sign "$dest/module.sig"
chown "$webuser:$webuser" "$dest/module.sig"
gpgconf --homedir "$keyhome" --kill all
echo "Module signé localement."
