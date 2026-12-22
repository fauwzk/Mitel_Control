#!/usr/bin/python3 -I
"""AGI du FreePBX (*885) : envoie l'enregistrement au serveur, relit le texte reconnu et le poste sur Discord.
Commandes : radios et AirPlay, météo, appel d'un poste. La variable RECO_DEST donne la destination Asterisk."""
import glob, json, os, re, signal, subprocess, sys, time, unicodedata, urllib.request

CONF, WEBHOOK = "/etc/fets-reconnaissance.conf", "/etc/repondeur-discord.url"
VOIX, TMP = "/usr/local/share/piper/voices/fr_FR-siwis-medium.onnx", "/var/spool/asterisk/tmp"


# touche du menu des radios, nom prononcé, façons de l'écrire (sans accents ni ponctuation)
RADIOS = [("1", "Ouane Paoueur", r"(1|one|un|ouane?|wan|won) ?(power|pover|pauvre|paoueur|pawer|powers)"),
          ("2", "Nostalgie", r"nostalgie?s?"),
          ("3", "Classiques", r"[ck]lass?i(que|k|c)s?"),
          ("4", "la musique AirPlay", r"(air|r|er|aire) ?(play|plays|plai|ple)")]
ORDRE = r"\b(radios?|mets?|mettre|mettez|lancer?|lancez|ecoute[rz]?|joue[rz]?|passe[rz]?|allume[rz]?|musique|veux|voudrais)\b"


METEO = r"\b(meteo|quel temps|temps (qu il )?(fait|fera|va)|previsions?)\b"

# poste, nom prononcé, façons de le demander après « appelle » (le numéro du poste marche toujours)
POSTES = [("13", "le fixe de la petite chambre", r"sangoma|fixe|petite chambre"),
          ("14", "le téléphone sans fil", r"sans fil|dect|yealink"),
          ("15", "le Mitel 68 63", r"6863i?"),
          ("16", "le Mitel 68 67", r"6867i?"),
          ("17", "le Mitel 69 20", r"6920i?"),
          ("12", "l'aïe faune", r"i ?phone|portable|mobile"),
          ("11", "la tour", r"tour"),
          ("10", "toute la maison", r"maison|tou[ts]? le monde|tous les (telephones|postes)"),
          ("20", "le poste de test", r"poste de test")]
# la reconnaissance écrit parfois « appellent », « appel » ou « à pelle » ; « je m'appelle » n'est pas un ordre
APPEL = r"(?<!\bm )(?<!\bs )(?<!\bt )\b(r?appell?(e|es|ent|er|ez|s)?|a (la )?pelles?|telephone[rz]? (a|au|aux)|joindre|contacte[rz]?|fai[ts] sonner)\b"


QUITTER = r"\b(quitte[rz]?|raccroche[rz]?|au revoir|arrete[rz]?|termine[rz]?|stop|c est tout)\b"


def trouver(texte):
    """(destination Asterisk, annonce) si la phrase est une commande, sinon None."""
    t = unicodedata.normalize("NFD", texte.lower().replace("œ", "oe"))
    t = " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).split())
    appel = re.search(APPEL, t)
    if appel:
        suite = re.sub(r"(?<=\d) (?=\d)", "", t[appel.end():])
        for poste, nom, motif in POSTES:
            if re.search(rf"\b({poste}|{motif})\b", suite):
                return f"from-internal,{poste},1", f"J'appelle {nom}."
        return None
    if re.search(QUITTER, t) and len(t.split()) <= 5:
        return "from-internal,*885,fin", ""
    ordre = re.search(ORDRE, t)
    for touche, nom, motif in RADIOS:
        if re.search(rf"\b{motif}\b", t) and (ordre or len(t.split()) <= 3):
            return f"svi-radios,{touche},1", f"Je lance {nom}. Pour revenir, tapez 0."
    if re.search(METEO, t):
        return "from-internal,*702,1", "Voici la météo."
    if re.search(r"\bradios?\b", t) and ordre:
        return "svi-radios,s,1", "Voici le menu des radios."
    return None


def agi(commande):
    print(commande, flush=True)
    return sys.stdin.readline()


def poster(url, corps, entetes, delai):
    with urllib.request.urlopen(urllib.request.Request(url, corps, entetes), timeout=delai) as r:
        return r.read()


def dire(texte, base):
    subprocess.run(["/usr/local/bin/piper", "-q", "--model", VOIX, "--length_scale", "1.08", "--output_file", base + "-v.wav"],
                   input=texte.replace("\n", " ").encode() + b"\n", check=True, timeout=25, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["sox", "-v", "0.7", base + "-v.wav", "-b", "16", "-c", "1", "-r", "16000", "-t", "wav", base + "-r.wav16",
                    "norm", "-3", "pad", "0.2", "0.3"], check=True, timeout=10, stderr=subprocess.DEVNULL)
    agi(f'STREAM FILE {base}-r ""')


def nettoyer(base):
    vieux = [f for f in glob.glob(TMP + "/reco-*") if time.time() - os.path.getmtime(f) > 600]
    for f in glob.glob(glob.escape(base) + "*") + vieux:
        try:
            os.remove(f)
        except OSError:
            pass


def main():
    signal.signal(signal.SIGHUP, signal.SIG_IGN)    # raccroché en cours de route : finir le ménage
    entetes = {}
    while ligne := sys.stdin.readline().strip():
        k, _, v = ligne.partition(": ")
        entetes[k] = v
    base = entetes.get("agi_arg_1", "")
    if not re.fullmatch(re.escape(TMP) + r"/reco-[\d.]+", base):
        return
    try:
        try:
            serveur = re.search(r"^SERVEUR=(http://\S+)", open(CONF).read(), re.M)[1].rstrip("/")
            with open(base + ".wav16", "rb") as f:
                r = json.loads(poster(serveur + "/transcrire", f.read(), {"Content-Type": "audio/wav"}, 40))
        except Exception as e:
            agi(f'VERBOSE "reconnaissance: {type(e).__name__}" 1')
            return dire("Désolé, la reconnaissance vocale ne répond pas.", base)
        texte = r["texte"].strip()[:1500]
        if not texte:
            agi('SET VARIABLE RECO_VIDE "1"')      # silence : le plan d'appel réécoute sans rien dire
            return
        agi('STREAM FILE custom/reco-daccord ""')
        qui = re.sub(r"[^\w +*-]", "", entetes.get("agi_callerid", "")) or "inconnu"
        message = f"🎙️ Reconnaissance vocale, poste `{qui}`\n> {' '.join(texte.split())}\n{r['duree']} s de son, reconnu en {r['calcul']} s"
        commande = trouver(texte)
        if commande:
            message += f"\n▶️ Commande : {commande[1] or 'quitter'}"
        envoye = True
        try:
            poster(open(WEBHOOK).read().strip(), json.dumps({"content": message, "allowed_mentions": {"parse": []}}).encode(),
                   {"Content-Type": "application/json", "User-Agent": "reconnaissance/1.0"}, 10)
        except Exception as e:
            envoye = False
            agi(f'VERBOSE "reconnaissance: Discord {type(e).__name__}" 1')
        if commande:
            agi(f'SET VARIABLE RECO_DEST "{commande[0]}"')
            return dire(commande[1], base) if commande[1] else None
        dire(f"J'ai compris : {texte}" + ("" if envoye else " . L'envoi sur Discord a échoué."), base)
    finally:
        nettoyer(base)


if __name__ == "__main__":
    main()
