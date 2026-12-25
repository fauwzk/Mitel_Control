#!/usr/bin/python3 -I
"""État du serveur modem et du proxy en JSON pour Zabbix. Lecture seule, sans adresse ni recherche."""
import datetime, json, re, subprocess, time, urllib.request, zoneinfo


def lancer(*commande):
    return subprocess.run(commande, capture_output=True, text=True, timeout=10).stdout


def lire(chemin, defaut=""):
    try:
        with open(chemin) as f:
            return f.read().strip()
    except OSError:
        return defaut


def actif(*services):
    return int(lancer("systemctl", "is-active", *services).split() == ["active"] * len(services))


maintenant = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Paris"))
minuit = "@" + str(int(maintenant.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()))


def journal(service, depuis):
    """Lignes (heure, texte) du service."""
    return [(int(e["__REALTIME_TIMESTAMP"]) / 1e6, e["MESSAGE"]) for e in map(json.loads, lancer(
        "journalctl", "-u", service, "--since", depuis, "-o", "json", "--output-fields=MESSAGE", "--no-pager").splitlines())
        if isinstance(e.get("MESSAGE"), str)]


modems = {}
for n in range(3):
    lignes = journal(f"fets-modem@{n}", minuit)
    base = f"/sys/class/net/ppp{n}/"
    connecte = int("peer" in lancer("ip", "-4", "-br", "a", "show", f"ppp{n}"))
    if connecte and not any("CONNECT " in t for _, t in lignes):  # appel commencé hier
        lignes_appel = journal(f"fets-modem@{n}", "-2days")
    else:
        lignes_appel = lignes
    vitesse = duree = 0
    if connecte:
        for quand, texte in reversed(lignes_appel):
            if m := re.search(r"CONNECT (\d+)", texte):
                vitesse, duree = int(m[1]), int(time.time() - quand)
                break
    # Vu du client : ce que le serveur envoie est ce qu'il reçoit
    descente, montee = int(lire(base + "statistics/tx_bytes", "0")), int(lire(base + "statistics/rx_bytes", "0"))
    fini = sum(int(a) + int(b) for _, t in lignes for a, b in re.findall(r"Sent (\d+) bytes, received (\d+) bytes", t))
    modems[str(1001 + n)] = {
        "service": actif(f"dmodemd@{n}", f"fets-modem@{n}"), "connecte": connecte, "vitesse": vitesse, "duree": duree,
        "descente": descente, "montee": montee, "volume": fini + descente + montee,
        "appels": sum("CONNECT " in t for _, t in lignes),
        "echecs": sum("Appel sans connexion" in t for _, t in lignes),
        "refus": sum("failed CHAP authentication" in t or "failed PAP authentication" in t for _, t in lignes)}

debut = time.monotonic()
try:
    page = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8888/", headers={"Host": "annee"}), timeout=8).read()
    repond, annee = 1, int(re.search(rb"<title>[^<]*?(\d{4})</title>", page)[1])
except Exception:
    repond, annee = 0, 0
temps = time.monotonic() - debut
textes = [t for _, t in journal("wayback", minuit)]
print(json.dumps({"modems": modems, "proxy": {
    "repond": repond, "dns": actif("dnsmasq"), "temps": round(temps, 3), "annee": annee,
    "pages": sum(t.startswith("[>]") and "[QI]" not in t for t in textes), "remplacees": sum(t.startswith("[+]") for t in textes),
    "recherches": sum(t.startswith("[?]") for t in textes),
    "absentes": sum(t.startswith(("[!] 404", "[!] 403")) for t in textes),
    "pannes": sum(t.startswith(("[!] Fetch", "[!] 5", "[!] 429", "[!] Copies", "[!] Recherche")) for t in textes)}}))
