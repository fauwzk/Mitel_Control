#!/usr/bin/python3 -I
"""Sur le FreePBX : fait sonner les téléphones quand un AirPlay commence. Rien en mode nuit,
ni si un téléphone écoute déjà. Tient aussi à jour le voyant de la touche AirPlay
(Custom:AIRPLAY : occupé sans musique, libre quand il y en a), et affiche le titre et
l'artiste sur les téléphones qui écoutent, à la place du nom du correspondant. Le retard
du son est réduit à chaque début."""
import array, datetime, fcntl, json, os, shutil, subprocess, tempfile, termios, threading, time, urllib.request, zoneinfo

URL = "http://10.19.13.254:8069/evenements"
RESERVE = 8000                  # octets de son gardés d'avance (0,25 s en 16 kHz, 16 bits)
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
    """Même règle que le mode nuit de la ligne fixe : 23 h - 7 h, sauf si *271 l'a changé.
    Couper le mode nuit avec *272 (« false_sticky ») ne concerne que la ligne fixe."""
    force = ast("database get TC 1").replace("Value:", "").strip()
    if force.startswith("true") or force == "false":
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


def rattraper():
    """Jette le son en trop qui attend entre ffmpeg et Asterisk : c'est autant de retard en moins."""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                commande = f.read()
            if b"ffmpeg" not in commande.split(b"\0")[0] or b":8069/musique" not in commande:
                continue
            fd = os.open(f"/proc/{pid}/fd/1", os.O_RDONLY | os.O_NONBLOCK)
            try:
                attente = array.array("i", [0])
                fcntl.ioctl(fd, termios.FIONREAD, attente)
                trop = (attente[0] - RESERVE) // 2 * 2      # échantillons de 2 octets
                if trop > 0:
                    print(f"retard du son réduit de {len(os.read(fd, trop)) / 32000:.1f} s", flush=True)
            finally:
                os.close(fd)
        except OSError:
            pass


def afficher():
    """Toutes les 2 s pendant la musique : met le morceau à l'écran des téléphones qui ne l'ont pas encore."""
    faits = {}
    while True:
        time.sleep(2)
        if not joue and not faits:
            continue
        texte = morceau if joue and morceau else "AirPlay"
        try:
            lignes = [l.split("!") for l in ast("core show channels concise").splitlines()]
            # Ni la ligne fixe ni Discord : le nom ne concerne que les téléphones de la maison
            canaux = {c[0] for c in lignes if len(c) > 6 and "airplay-hd" in c[6] and not c[0].startswith(("PJSIP/SPA8800", "PJSIP/Discord"))}
            faits = {c: t for c, t in faits.items() if c in canaux}
            for c in canaux:
                if faits.get(c, "AirPlay" if not joue else None) != texte:
                    ast(f'dialplan set chanvar {c} CONNECTEDLINE(name-charset,i) utf8')
                    ast(f'dialplan set chanvar {c} CONNECTEDLINE(num,i) *884')
                    ast(f'dialplan set chanvar {c} CONNECTEDLINE(name) "{texte}"')
                faits[c] = texte
            if not joue:
                faits = {}
        except (OSError, subprocess.SubprocessError) as e:
            print(f"affichage : {e}", flush=True)


def lisible(infos):
    """« Titre - Artiste », sans les caractères que la console d'Asterisk interprète."""
    parties = [infos.get("titre", ""), infos.get("artiste", "")]
    texte = " - ".join(p for p in parties if p).replace('"', "'")
    return "".join(x for x in texte if x.isprintable() and x not in '\\;<>')[:80].strip()


joue, morceau = False, ""
threading.Thread(target=afficher, daemon=True).start()
while True:
    try:
        with urllib.request.urlopen(URL, timeout=60) as r:
            for ligne in r:
                ligne = ligne.strip()
                if ligne == b"debut":
                    rattraper()
                    appeler()
                elif ligne in (b"musique", b"silence"):
                    joue = ligne == b"musique"
                    voyant(joue)
                elif ligne.startswith(b"titre "):
                    morceau = lisible(json.loads(ligne[6:]))
    except (OSError, ValueError) as e:
        print(f"relais injoignable : {e}", flush=True)
    joue = False
    voyant(False)
    time.sleep(10)
