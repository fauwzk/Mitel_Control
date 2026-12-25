#!/usr/bin/python3 -I
"""État du Proxmox en JSON pour Zabbix : disque, stockages, machines, ou « sauvegardes ». Lecture seule."""
import glob, json, os, re, subprocess, sys, time

INDEX = "/var/log/pve/tasks/index"
RECENT = 36 * 3600


def lire(chemin):
    try:
        with open(chemin, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def machines():
    """Lit le relevé que le Proxmox tient lui-même, sans lancer ses commandes, plus lourdes."""
    for ligne in lire("/etc/pve/.rrd").splitlines():
        if m := re.match(r"pve-vm-[\d.]+/(\d+):[^:]*:([^:]*):([^:]*):(\d)", ligne):
            if m[4] == "0":  # pas les modèles
                conf = lire(f"/etc/pve/lxc/{m[1]}.conf") or lire(f"/etc/pve/qemu-server/{m[1]}.conf")
                yield m[1], m[2], m[3] == "running", conf.split("\n[")[0]


def etat():
    s = json.loads(subprocess.run(["smartctl", "-j", "-A", "-H", "/dev/nvme0n1"], capture_output=True, text=True, timeout=8).stdout)
    n = s["nvme_smart_health_information_log"]
    puces = [int(lire(f)) for h in glob.glob("/sys/class/hwmon/*") if lire(h + "/name").strip() == "coretemp"
             for f in glob.glob(h + "/temp*_input")]
    stockages = {}
    for ligne in lire("/etc/pve/.rrd").splitlines():
        if m := re.match(r"pve-storage-[\d.]+/[^/]+/([^:]+):(\d+):(\d+):(\d+)", ligne):
            stockages[m[1]] = {"actif": int(time.time() - int(m[2]) < 300), "util": round(100 * int(m[4]) / max(int(m[3]), 1), 1)}
    return {"disque": {"sain": int(s["smart_status"]["passed"]), "temperature": n["temperature"], "usure": n["percentage_used"],
                       "erreurs": n["media_errors"], "coupures": n["unsafe_shutdowns"]},
            "cpu_temperature": max(puces) / 1000 if puces else None, "stockages": stockages,
            # 0 : devrait tourner, 1 : arrêtée exprès (pas de démarrage automatique), 2 : en marche
            "machines": [{"id": i, "nom": nom, "etat": 2 if marche else 0 if re.search(r"^onboot: 1", conf, re.M) else 1}
                         for i, nom, marche, conf in sorted(machines(), key=lambda m: int(m[0]))]}


def sauvegardes():
    taches = re.findall(r"^UPID:[^:]+:\w+:\w+:(\w+):vzdump::\S+ (?:\d+ )?(\w+) (.*)$", lire(INDEX + ".1") + lire(INDEX), re.M)
    debut, fin, resultat = max(taches, key=lambda t: int(t[1], 16)) if taches else ("0", "0", "aucune")
    dossier = re.search(r"^dir: hetzner-sftp\n(?:\s+.*\n)*?\s+path (\S+)", lire("/etc/pve/storage.cfg"), re.M)[1] + "/dump/"
    dernieres = {}
    for f in os.scandir(dossier):
        if m := re.match(r"vzdump-\w+-(\d+)-(\d{4}(?:_\d\d){2}-(?:\d\d_?){3})\.(?:tar|vma)\S*(?<!\.notes)$", f.name):
            quand = time.mktime(time.strptime(m[2], "%Y_%m_%d-%H_%M_%S"))
            if quand > dernieres.get(m[1], (0,))[0]:
                dernieres[m[1]] = quand, f.stat().st_size
    absentes = []
    for i, nom, _, conf in machines():
        creee = re.search(r"^meta: .*ctime=(\d+)", conf, re.M)
        repere = dernieres[i][0] if i in dernieres else int(creee[1]) if creee else 0
        if time.time() - repere > RECENT:
            absentes.append(nom)
    return {"ok": int(resultat == "OK"), "fin": int(fin, 16), "duree": int(fin, 16) - int(debut, 16), "resultat": resultat[:200],
            "machines": len(dernieres), "taille": sum(t for _, t in dernieres.values()),
            "absentes": len(absentes), "noms_absentes": ", ".join(absentes) or "aucune"}


print(json.dumps(sauvegardes() if sys.argv[1:] == ["sauvegardes"] else etat(), ensure_ascii=False))
