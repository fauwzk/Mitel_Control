#!/usr/bin/python3 -I
"""Envoie sur Discord le résumé de la veille, tiré de la base de Zabbix. Tourne sur fets-host, chaque matin.

  resume-quotidien.py              envoie le résumé à l'adresse Discord des alertes Zabbix
  resume-quotidien.py --afficher   montre le résumé sans l'envoyer"""
import datetime, json, subprocess, sys, urllib.request, zoneinfo

PARIS = zoneinfo.ZoneInfo("Europe/Paris")
JOURS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
aujourdhui = datetime.datetime.now(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
hier = (aujourdhui - datetime.timedelta(hours=12)).replace(hour=0)
DEBUT, FIN = int(hier.timestamp()) + 60, int(aujourdhui.timestamp())


def sql(requete):
    r = subprocess.run(["docker", "exec", "-i", "supervision-db-1", "psql", "-U", "zabbix", "-At", "-F", "\t"],
                       input=requete, capture_output=True, text=True, timeout=60, check=True)
    return [l.split("\t") for l in r.stdout.splitlines()]


def valeurs(hote, choix):
    """Par clé : la plus grande valeur d'hier, ou la dernière connue si choix vaut « derniere »."""
    corps = ("max(v.value)", f"v.clock between {DEBUT} and {FIN - 1}") if choix == "hier" else ("(array_agg(v.value order by v.clock desc))[1]", f"v.clock > {FIN - 172800}")
    lignes = []
    for table in ("history_uint", "history"):
        lignes += sql(f"select i.key_, {corps[0]} from items i join hosts h using(hostid) join {table} v using(itemid) "
                      f"where h.host = '{hote}' and h.status = 0 and {corps[1]} and i.key_ ~ '^(ligne|modem|proxy|sauvegarde|disque|stockage)[.]' group by i.key_;")
    return {c: float(v) for c, v in lignes}


def nombre(n, mot):
    return f"{n:.0f} {mot}{'s' if n >= 2 else ''}"


def minutes(s):
    return "moins d'une minute" if s < 60 else f"{s // 60:.0f} min" if s < 3600 else f"{s // 3600:.0f} h {s % 3600 // 60:02.0f}"


def volume(o):
    return (f"{o / 1e9:.1f} Go" if o >= 1e9 else f"{o / 1e6:.1f} Mo" if o >= 1e6 else f"{o / 1e3:.0f} Ko").replace(".", ",")


def resume():
    l, m, p = valeurs("FreePBX", "hier"), valeurs("Serveur modem", "hier"), valeurs("Proxmox", "derniere")
    messages = valeurs("FreePBX", "derniere").get("ligne.messages", 0)
    t = [f"📋 **Résumé du {JOURS[hier.weekday()]} {hier.day} {MOIS[hier.month - 1]}**"]
    if l:
        t.append(f"☎️ Ligne fixe : {nombre(l.get('ligne.recus', 0), 'appel')} reçu(s) ({minutes(l.get('ligne.duree_recus', 0))}), "
                 f"{l.get('ligne.emis', 0):.0f} émis ({minutes(l.get('ligne.duree_emis', 0))})".replace("appels reçu(s)", "appels reçus").replace("appel reçu(s)", "appel reçu").replace(" (moins d'une minute)", ""))
    t.append(f"📨 Répondeur : {nombre(messages, 'message')} à écouter" if messages else "📨 Répondeur : rien à écouter")
    if m:
        appels = {n: m.get(f"modem.appels[{n}]", 0) for n in ("1001", "1002", "1003")}
        total = sum(m.get(f"modem.volume[{n}]", 0) for n in appels)
        detail = ", ".join(f"{n} : {a:.0f}" for n, a in appels.items() if a)
        t.append(f"📠 Modems : {nombre(sum(appels.values()), 'connexion')} ({detail}), {volume(total)}" if detail else "📠 Modems : aucune connexion")
        if m.get("proxy.pages"):
            t.append(f"🕰️ Web d'autrefois : {nombre(m['proxy.pages'], 'page')}, {nombre(m.get('proxy.recherches', 0), 'recherche')}")
    if "sauvegarde.ok" in p:
        fin = datetime.datetime.fromtimestamp(p["sauvegarde.fin"], PARIS)
        t.append(("💾 Sauvegarde : réussie" if p["sauvegarde.ok"] else "🔴 Sauvegarde : **en échec**") + f" le {fin:%d/%m à %H:%M}, "
                 f"{nombre(p['sauvegarde.machines'], 'machine')}, {volume(p['sauvegarde.taille'])}")
        if p.get("sauvegarde.absentes"):
            t.append(f"⚠️ {nombre(p['sauvegarde.absentes'], 'machine')} sans sauvegarde récente")
    if "disque.usure" in p:
        t.append(f"🖥️ Proxmox : disque plein à {p.get('stockage.util[local-lvm]', 0):.0f} %, usé à {p['disque.usure']:.0f} %, {p['disque.temperature']:.0f} °C")
    ouverts = [n for n, in sql(
        "select distinct p.name from problem p join triggers t on t.triggerid = p.objectid join functions f using(triggerid) join items i using(itemid) "
        "join hosts h using(hostid) where p.source = 0 and p.object = 0 and p.r_eventid is null and p.severity >= 2 and t.status = 0 and i.status = 0 and h.status = 0 order by 1;")]
    t.append("✅ Aucun problème en cours" if not ouverts else f"⚠️ En cours : {', '.join(ouverts[:8])}" + (f" et {len(ouverts) - 8} autre(s)" if len(ouverts) > 8 else ""))
    return "\n".join(t)[:1900]


texte = resume()
if sys.argv[1:] == ["--afficher"]:
    print(texte)
    sys.exit()
adresses = sql("select sendto from media m join media_type t using(mediatypeid) where t.name = 'Discord' and m.active = 0 limit 1;")
if not adresses:
    sys.exit("Aucune adresse Discord dans Zabbix : lancer alertes-discord.py d'abord.")
corps = json.dumps({"content": texte, "allowed_mentions": {"parse": []}}).encode()
try:
    urllib.request.urlopen(urllib.request.Request(adresses[0][0], corps, {"Content-Type": "application/json", "User-Agent": "resume/1.0"}), timeout=20).close()
except Exception as e:  # sans l'adresse, qui est secrète
    sys.exit(f"Discord a refusé le résumé ({type(e).__name__} {getattr(e, 'code', '')}).")
