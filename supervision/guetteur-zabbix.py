#!/usr/bin/python3 -I
"""Prévient sur Discord quand Zabbix ne surveille plus rien. Tourne sur le FreePBX, toutes les 5 minutes.

ligne-fixe-etat, lancé par Zabbix toutes les 15 secondes, touche le fichier PASSAGE : s'il vieillit, Zabbix est en panne."""
import datetime, json, os, time, urllib.request, zoneinfo

DOSSIER = "/run/guetteur-zabbix/"
PASSAGE, ALERTE, WEBHOOK = DOSSIER + "passage", DOSSIER + "alerte", "/etc/repondeur-discord.url"
DELAI = 600


def envoyer(texte):
    with open(WEBHOOK) as f:
        url = f.read().strip()
    corps = json.dumps({"content": texte, "allowed_mentions": {"parse": []}}).encode()
    urllib.request.urlopen(urllib.request.Request(url, corps, {"Content-Type": "application/json", "User-Agent": "guetteur/1.0"}), timeout=20).close()


if not os.path.exists(PASSAGE):  # après un démarrage, le délai part de maintenant
    open(PASSAGE, "w").close()
vu = os.path.getmtime(PASSAGE)
panne, signale = time.time() - vu > DELAI, os.path.exists(ALERTE)
quand = datetime.datetime.fromtimestamp(vu, zoneinfo.ZoneInfo("Europe/Paris"))
# Si Discord refuse, l'état ne change pas : nouvel essai 5 minutes plus tard
if panne and not signale:
    envoyer(f"🔴 Zabbix ne surveille plus rien depuis {quand:%H:%M}. Vérifie fets-host (10.19.13.254) : aucune autre alerte n'arrivera d'ici là.")
    open(ALERTE, "w").close()
elif signale and not panne:
    envoyer("🟢 Zabbix surveille à nouveau.")
    os.remove(ALERTE)
