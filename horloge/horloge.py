#!/usr/bin/python3 -I
"""AGI : horloge parlante (*60). Donne l'heure et la date, puis trois annonces « au quatrième top ».

Le dernier top est calé sur l'horloge du serveur (synchronisée par NTP). 0 ou # : quitter.
Test sans téléphone : horloge.py --texte
"""
import array, datetime, os, signal, subprocess, sys, tempfile, threading, time, wave, zoneinfo

VOIX = "/usr/local/share/piper/voices/fr_FR-siwis-medium.onnx"
TMP = "/var/spool/asterisk/tmp"
PARIS = zoneinfo.ZoneInfo("Europe/Paris")
TAUX = ((8000, "wav"), (16000, "wav16"))
ANNONCES = 3
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
UNITES = ["zéro", "une", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
          "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]


def nombre(n):
    """De 0 à 59, au féminin (heures, minutes, secondes)."""
    if n < 20:
        return UNITES[n]
    dizaine = ["vingt", "trente", "quarante", "cinquante"][n // 10 - 2]
    return dizaine + ("" if n % 10 == 0 else " et une" if n % 10 == 1 else "-" + UNITES[n % 10])


def heure(t):
    return "minuit" if t.hour == 0 else "midi" if t.hour == 12 else f"{nombre(t.hour)} heure{'s' if t.hour > 1 else ''}"


def accueil(t):
    minutes = f" {nombre(t.minute)}" if t.minute else ""
    jour = "premier" if t.day == 1 else t.day
    return (f"{'Bonjour' if 5 <= t.hour < 18 else 'Bonsoir'}. Il est {heure(t)}{minutes}. "
            f"Nous sommes le {JOURS[t.weekday()]} {jour} {MOIS[t.month - 1]}.")


def top(t):
    parties = [heure(t)]
    if t.minute:
        parties.append(f"{nombre(t.minute)} minute{'s' if t.minute > 1 else ''}")
    if t.second:
        parties.append(f"{nombre(t.second)} secondes")
    fin = "" if t.second else " précises" if t.minute or t.hour not in (0, 12) else " précis"
    return f"Au quatrième top, il sera {', '.join(parties)}{fin}."


def parler(texte, dossier, nom):
    """Échantillons de la phrase, pour chaque taux."""
    brut = f"{dossier}/{nom}.wav"
    subprocess.run(["/usr/local/bin/piper", "-q", "--model", VOIX, "--length_scale", "1.08", "--sentence_silence", "0.35", "--output_file", brut],
                   input=texte.encode() + b"\n", check=True, timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sons = {}
    for taux, _ in TAUX:
        r = subprocess.run(["/usr/bin/sox", "-v", "0.9", brut, "-t", "raw", "-e", "signed-integer", "-b", "16", "-c", "1", "-r", str(taux), "-",
                            "highpass", "90", "norm", "-3"], check=True, timeout=10, capture_output=True)
        sons[taux] = array.array("h", r.stdout)
    return sons


def tops(taux):
    """Trois tops brefs et un long : le quatrième commence exactement 3 secondes après le début."""
    import math
    son = array.array("h", bytes(2 * int(taux * 3.6)))
    for debut, duree in ((0, .1), (1, .1), (2, .1), (3, .5)):
        n = int(taux * duree)
        for i in range(n):
            fondu = min(1, i / (taux * .005), (n - i) / (taux * .005))
            son[int(taux * debut) + i] = int(7000 * fondu * math.sin(2 * math.pi * 1000 * i / taux))
    return son


def ecrire(base, sons):
    for taux, ext in TAUX:
        with wave.open(f"{base}.{ext}", "wb") as w:
            w.setparams((1, 2, taux, 0, "NONE", ""))
            w.writeframes(sons[taux].tobytes())


def agi(commande):
    print(commande, flush=True)
    return sys.stdin.readline()


def lire(base):
    """Vrai si l'appel continue ; faux si l'appelant raccroche ou tape 0 ou #."""
    return "result=0" in agi(f'STREAM FILE {base} "0#"')


class Annonce(threading.Thread):
    """Prépare la phrase suivante pendant que la précédente est lue."""

    def __init__(self, depart, dossier, nom):
        super().__init__(daemon=True)
        self.cible = int((depart + 11) // 5 + 1) * 5        # 11 s : la phrase et ses tops
        self.dossier, self.nom, self.sons = dossier, nom, None
        self.start()

    def run(self):
        self.sons = parler(top(datetime.datetime.fromtimestamp(self.cible, PARIS)), self.dossier, self.nom)

    def jouer(self):
        self.join()
        if not self.sons:
            return False
        parole = len(self.sons[16000]) / 16000
        attente = self.cible - 3 - .4 - parole - time.time()
        if attente < 0:                                     # trop tard : on refait pour un peu plus loin
            return Annonce(time.time() + 2, self.dossier, self.nom + "b").jouer()
        sons = {t: array.array("h", bytes(2 * int(t * attente))) + self.sons[t] + array.array("h", bytes(2 * int(t * .4))) + tops(t) for t, _ in TAUX}
        base = f"{self.dossier}/{self.nom}-fin"
        ecrire(base, sons)
        return lire(base)


def main():
    if "--texte" in sys.argv:
        t = datetime.datetime.now(PARIS)
        print(accueil(t), top(t), sep="\n")
        return
    signal.signal(signal.SIGHUP, signal.SIG_IGN)            # raccroché : finir le ménage
    while sys.stdin.readline().strip():
        pass
    with tempfile.TemporaryDirectory(dir=TMP, prefix="horloge-") as d:
        os.chmod(d, 0o755)
        sons = parler(accueil(datetime.datetime.now(PARIS)), d, "accueil")
        ecrire(f"{d}/debut", sons)
        duree = len(sons[16000]) / 16000
        annonce = Annonce(time.time() + duree + .3, d, "top1")
        suite = lire(f"{d}/debut")
        for i in range(2, ANNONCES + 2):
            if not suite:
                return
            suivante = Annonce(annonce.cible + 1.2, d, f"top{i}") if i <= ANNONCES else None
            suite, annonce = annonce.jouer(), suivante


main()
