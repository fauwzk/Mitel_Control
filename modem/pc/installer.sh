#!/bin/bash
# Installe le modem virtuel et ses icônes sur le PC d'essai (Debian 13, Xfce), depuis ce dossier, en root.
set -e
cd "$(dirname "$0")"; U=axel; H=/home/$U
# gio et son service, pour marquer les icônes comme fiables
DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends libglib2.0-bin gvfs gvfs-daemons
install -d /opt/dmodem /etc/firefox/policies
install -m755 modem-virtuel attendre-sip.py /opt/dmodem/
install -m755 modem-appel modem-raccroche web-autrefois /usr/local/bin/
install -m644 modem-virtuel.service /etc/systemd/user/
# L'appel précédent peut finir en « NO CARRIER » : ATZ est répété, et les échecs ne comptent qu'ensuite
numero(){ # numéro, utilisateur
cat > /etc/ppp/chat-$1 <<C
TIMEOUT 7 '' ATZ OK-ATZ-OK-ATZ-OK ATX3M1L2
ABORT 'NO CARRIER' ABORT BUSY ABORT 'NO ANSWER' ABORT 'NO DIALTONE' ABORT ERROR
OK ATS117=2 OK AT+MS=90 OK ATDT$1
TIMEOUT 50 CONNECT '\c'
C
cat > /etc/ppp/peers/modem$1 <<C
/run/user/$(id -u $U)/modem
115200
connect "/usr/sbin/chat -v -S -s -f /etc/ppp/chat-$1"
user $2
noauth
local
nocrtscts
nodetach
noipdefault
defaultroute
replacedefaultroute
noipv6
usepeerdns
asyncmap a0000
logfile /var/log/modem.log
C
}
numero 1001 internet; numero 1002 internet; numero 1003 local
# Sinon le navigateur passerait par le réseau en IPv6 au lieu du modem
echo 'net.ipv6.conf.all.disable_ipv6=1' > /etc/sysctl.d/90-modem.conf; sysctl -q -p /etc/sysctl.d/90-modem.conf
cat > /etc/firefox/policies/policies.json <<'C'
{"policies": {"DisableTelemetry": true, "DontCheckDefaultBrowser": true, "NoDefaultBookmarks": true,
 "OverrideFirstRunPage": "", "DNSOverHTTPS": {"Enabled": false, "Locked": true},
 "Homepage": {"URL": "about:blank"},
 "Preferences": {"dom.security.https_first": {"Value": false, "Status": "locked"},
                 "dom.security.https_first_schemeless": {"Value": false, "Status": "locked"}}}}
C
B=$H/Bureau; install -d -o $U -g $U $B $H/.config $H/.config/autostart
printf 'XDG_DESKTOP_DIR="$HOME/Bureau"\n' > $H/.config/user-dirs.dirs
icone(){ printf '[Desktop Entry]\nType=Application\nName=%s\nExec=%s\nIcon=%s\nTerminal=false\n' "$2" "$3" "$4" > "$B/$1.desktop"; }
icone 1-internet "Internet (1001)" "modem-appel 1001" internet-web-browser
icone 2-autrefois "Web d'autrefois (1002)" "modem-appel 1002" preferences-system-time
icone 3-maison "Internet et maison (1003)" "modem-appel 1003" user-home
icone 4-raccrocher "Raccrocher" "modem-appel fin" process-stop
icone 5-annee "Choisir l'année" "web-autrefois http://annee/" calendar
icone 7-recherche "Chercher un site" "web-autrefois http://recherche/" system-search
icone 6-netsurf "NetSurf" "netsurf-gtk" internet-news-reader
chmod 755 $B/*.desktop
# Xfce demande sinon une confirmation à chaque icône
cat > /usr/local/bin/icones-fiables <<'C'
#!/bin/bash
for f in "$HOME"/Bureau/*.desktop; do gio set -t string "$f" metadata::xfce-exe-checksum "$(sha256sum "$f" | cut -d' ' -f1)"; done
C
chmod 755 /usr/local/bin/icones-fiables
printf '[Desktop Entry]\nType=Application\nName=Icones fiables\nExec=icones-fiables\n' > $H/.config/autostart/icones.desktop
# Thème clair aux icônes lisibles
cat > $H/.config/autostart/theme.desktop <<'C'
[Desktop Entry]
Type=Application
Name=Theme
Exec=sh -c "xfconf-query -c xsettings -p /Net/IconThemeName -n -t string -s elementary-xfce; xfconf-query -c xsettings -p /Net/ThemeName -n -t string -s Greybird"
C
chown -R $U:$U $B $H/.config
# Accès : fichier « secrets » (utilisateur * motdepasse *), à côté de ce script, jamais dans le dépôt
if [ -f secrets ]; then
  install -m600 secrets /etc/ppp/chap-secrets; install -m600 secrets /etc/ppp/pap-secrets; rm secrets
fi
# http://annee est un nom sans point : systemd-resolved ne le demande pas au DNS par défaut
install -d /etc/systemd/resolved.conf.d
printf '[Resolve]\nResolveUnicastSingleLabel=yes\nLLMNR=no\nMulticastDNS=no\n' > /etc/systemd/resolved.conf.d/modem.conf
systemctl restart systemd-resolved
# Pendant l'appel, tous les noms sont demandés au DNS donné par le serveur modem
cat > /etc/ppp/ip-up.d/vider-dns <<'C'
#!/bin/sh
[ -n "$DNS1" ] && resolvectl dns "$PPP_IFACE" $DNS1 $DNS2 && resolvectl domain "$PPP_IFACE" '~.'
resolvectl flush-caches || true
C
printf '#!/bin/sh\nresolvectl flush-caches || true\n' > /etc/ppp/ip-down.d/vider-dns
chmod 755 /etc/ppp/ip-up.d/vider-dns /etc/ppp/ip-down.d/vider-dns
touch /var/log/modem.log; chmod 644 /var/log/modem.log
systemctl --global enable modem-virtuel.service
echo "Installé"
