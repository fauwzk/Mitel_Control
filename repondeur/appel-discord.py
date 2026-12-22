#!/usr/bin/python3 -I
"""AGI : annonce sur Discord un appel reçu sur la ligne fixe (numéro, et nom si c'est un contact).

Lancé par [filtre-contacts]. L'envoi se fait en arrière-plan : l'appel n'attend pas Discord.
L'adresse du webhook est celle du répondeur (/etc/repondeur-discord.url).
"""
import datetime, json, os, re, sys, syslog, urllib.request, zoneinfo

WEBHOOK = "/etc/repondeur-discord.url"


def message(numero, nom, maintenant):
    chiffres = re.sub(r"[^\d+]", "", numero) if re.fullmatch(r"[\d+ .()-]+", numero) else ""
    if re.fullmatch(r"0\d{9}", chiffres):
        chiffres = " ".join(chiffres[i:i + 2] for i in range(0, 10, 2))
    nom = re.sub(r"[`\r\n]", "", nom).strip()[:60]
    qui = f"`{chiffres}`" if chiffres else "numéro masqué"
    if nom and nom != "Unknown":
        qui = f"`{nom}` ({qui})"
    return f"☎️ Appel sur la ligne fixe : {qui}, à {maintenant:%H:%M}"


def envoyer(texte):
    corps = json.dumps({"content": texte, "allowed_mentions": {"parse": []}}).encode()
    r = urllib.request.Request(open(WEBHOOK).read().strip(), corps, {"Content-Type": "application/json", "User-Agent": "repondeur/1.0"})
    urllib.request.urlopen(r, timeout=15).close()


def main():
    entetes = {}
    while ligne := sys.stdin.readline().strip():
        cle, _, valeur = ligne.partition(": ")
        entetes[cle] = valeur
    print("GET VARIABLE CMCID", flush=True)
    r = re.search(r"result=1 \((.*)\)", sys.stdin.readline())
    texte = message(entetes.get("agi_callerid", ""), r.group(1) if r else "", datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Paris")))
    if os.fork():
        return
    os.setsid()
    nul = os.open(os.devnull, os.O_RDWR)
    for f in (0, 1, 2):
        os.dup2(nul, f)
    os.closerange(3, 256)
    try:
        envoyer(texte)
    except Exception as e:
        syslog.syslog(f"appel-discord : {type(e).__name__} {getattr(e, 'code', '')}")
    os._exit(0)


if __name__ == "__main__":
    main()
