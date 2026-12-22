#!/usr/bin/python3 -I
"""Sur le FreePBX : fait sonner les téléphones quand un AirPlay commence. Rien en mode nuit,
ni si un téléphone écoute déjà. Tient aussi à jour le voyant de la touche AirPlay
(Custom:AIRPLAY : occupé sans musique, libre quand il y en a)."""
import datetime, os, shutil, subprocess, tempfile, time, urllib.request, zoneinfo

URL = "http://10.19.13.254:8069/evenements"
APPEL = """Channel: Local/s@airplay-appel/n
Codecs: slin16
CallerID: "AirPlay" <*884>
MaxRetries: 0
WaitTime: 30
Application: MusicOnHold
Data: airplay-hd
"""


def ast(commande):
    return subprocess.run(["asterisk", "-rx", commande], capture_output=True, text=True, timeout=10).stdout


def nuit():
    """Même règle que le mode nuit de la ligne fixe : 23 h - 7 h, sauf si *271 l'a changé."""
    force = ast("database get TC 1").replace("Value:", "").strip()
    if force.startswith(("true", "false")):
        return force.startswith("true")
    h = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Paris")).hour
    return h >= 23 or h < 7


def ecoute():
    """Un téléphone est-il déjà sur la musique AirPlay (*884, menu des radios ou appel automatique) ?"""
    return "airplay-hd" in ast("core show channels concise")


def appeler():
    if ecoute():
        print("AirPlay commence, un téléphone écoute déjà : pas d'appel", flush=True)
        return
    if nuit() or ast("database get AIRPLAY appel").strip() == "Value: 0":
        print("AirPlay commence, pas d'appel (mode nuit ou appel coupé)", flush=True)
        return
    fd, chemin = tempfile.mkstemp(suffix=".call", dir="/var/spool/asterisk/tmp")
    with os.fdopen(fd, "w") as f:
        f.write(APPEL)
    shutil.move(chemin, "/var/spool/asterisk/outgoing/")
    print("AirPlay commence, appel des téléphones", flush=True)


def voyant(musique):
    ast("devstate change Custom:AIRPLAY " + ("NOT_INUSE" if musique else "INUSE"))


while True:
    try:
        with urllib.request.urlopen(URL, timeout=60) as r:
            for ligne in r:
                ligne = ligne.strip()
                if ligne == b"debut":
                    appeler()
                elif ligne in (b"musique", b"silence"):
                    voyant(ligne == b"musique")
    except OSError as e:
        print(f"relais injoignable : {e}", flush=True)
    voyant(False)
    time.sleep(10)
