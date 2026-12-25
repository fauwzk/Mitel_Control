#!/usr/bin/python3 -I
"""Ajoute FusionPBX à Zabbix : serveur, postes, liaisons et tableau « Fets ». À relancer sans risque."""
import getpass, json, sys, urllib.request

ADRESSE = "http://127.0.0.1:" + (sys.argv[1] if len(sys.argv) > 1 else "8068") + "/api_jsonrpc.php"
HOTE, IP = "FusionPBX", "10.19.13.20"
jeton = None


class Refus(Exception):
    pass


def api(methode, params):
    h = {"Content-Type": "application/json-rpc"}
    if jeton:
        h["Authorization"] = "Bearer " + jeton
    corps = json.dumps({"jsonrpc": "2.0", "method": methode, "params": params, "id": 1}).encode()
    r = json.load(urllib.request.urlopen(urllib.request.Request(ADRESSE, corps, h), timeout=60))
    if "error" in r:
        raise Refus(f"Zabbix refuse {methode} : {r['error'].get('data')}")
    return r["result"]


def etape(type_, params=""):
    return {"type": type_, "params": params, "error_handler": 0, "error_handler_params": ""}


def creer_hote():
    groupes = api("hostgroup.get", {"filter": {"name": "Téléphonie"}, "output": ["groupid"]})
    groupe = groupes[0]["groupid"] if groupes else api("hostgroup.create", {"name": "Téléphonie"})["groupids"][0]
    modeles = api("template.get", {"filter": {"host": ["ICMP Ping", "Linux by Zabbix agent"]}, "output": ["templateid"]})
    if len(modeles) != 2:
        raise Refus("Modèles « ICMP Ping » ou « Linux by Zabbix agent » introuvables.")
    return api("host.create", {
        "host": HOTE, "groups": [{"groupid": groupe}], "templates": modeles,
        "interfaces": [{"type": 1, "main": 1, "useip": 1, "ip": IP, "dns": "", "port": "10050"}],
        "macros": [{"macro": "{$LIGNE_DELAI}", "value": "5m"},
                   # Le conteneur montre la charge de tout le Proxmox
                   {"macro": "{$LOAD_AVG_PER_CPU.MAX.WARN}", "value": "10"}]})["hostids"][0]


def remplir_hote(hote):
    carte = api("valuemap.create", {"hostid": hote, "name": "Ligne", "mappings": [
        {"type": 0, "value": "0", "newvalue": "Hors ligne"}, {"type": 0, "value": "1", "newvalue": "En ligne"}]})["valuemapids"][0]
    interface = api("hostinterface.get", {"hostids": hote, "output": ["interfaceid"]})[0]["interfaceid"]

    def element(nom, cle, **p):
        return api("item.create", {"hostid": hote, "name": nom, "key_": cle, **p})["itemids"][0]

    # Mémoire du conteneur : celle du modèle montre parfois celle du Proxmox
    element("Mémoire du conteneur : totale", "lxc.memory.total", type=0, value_type=3, units="B", delay="1m", interfaceid=interface)
    element("Mémoire du conteneur : disponible", "lxc.memory.available", type=0, value_type=3, units="B", delay="30s", history="7d", interfaceid=interface)
    element("Mémoire du conteneur : utilisée", "lxc.memory.util", type=15, value_type=0, units="%", delay="30s", history="7d",
            params="100-100*last(//lxc.memory.available)/last(//lxc.memory.total)")
    releve = element("FreeSWITCH : relevé", "freeswitch.etat", type=0, value_type=4, delay="15s", history="0", interfaceid=interface)
    suite = {"type": 18, "master_itemid": releve, "delay": "0", "value_type": 3, "history": "7d"}
    element("Appels en cours", "freeswitch.appels", **suite, preprocessing=[etape(12, "$.appels"), etape(20, "1m")])
    regle = api("discoveryrule.create", {
        "hostid": hote, "name": "Postes et liaisons", "key_": "freeswitch.lignes", "type": 18, "master_itemid": releve, "delay": "0",
        "lifetime_type": 0, "lifetime": "7d", "enabled_lifetime_type": 2, "preprocessing": [etape(12, "$.lignes")],
        "lld_macro_paths": [{"lld_macro": "{#ID}", "path": "$.id"}, {"lld_macro": "{#NOM}", "path": "$.nom"}]})["itemids"][0]
    api("itemprototype.create", {
        "hostid": hote, "ruleid": regle, "name": "Ligne {#NOM} : en ligne", "key_": "freeswitch.ligne.etat[{#ID}]", **suite, "valuemapid": carte,
        "preprocessing": [etape(12, "$.lignes[?(@.id=='{#ID}')].en_ligne.first()"), etape(20, "1m")]})
    ligne = f"/{HOTE}/freeswitch.ligne.etat[{{#ID}}]"
    api("triggerprototype.create", {
        "description": "{#NOM} hors ligne", "priority": 3, "recovery_mode": 1, "recovery_expression": f"last({ligne})=1",
        "expression": f"max({ligne},{{$LIGNE_DELAI}})=0 and max({ligne},1h)=1"})
    api("trigger.create", [
        {"description": "FreeSWITCH ne répond plus", "priority": 4, "expression": f"nodata(/{HOTE}/freeswitch.appels,5m)=1"},
        {"description": "Mémoire du FusionPBX presque pleine", "priority": 3, "expression": f"min(/{HOTE}/lxc.memory.util,5m)>90"}])
    inutiles = api("item.get", {"hostids": hote, "output": ["itemid"], "filter": {"key_": [
        "system.sw.packages.get", "vm.memory.size[pavailable]", "vm.memory.size[total]", "vm.memory.util", "vm.memory.size[available]"]}})
    for i in inutiles:
        api("item.update", {"itemid": i["itemid"], "status": 1})


def completer_tableau(hote):
    """Ajoute FusionPBX aux deux nids d'abeilles, sans toucher au reste."""
    tableaux = api("dashboard.get", {"filter": {"name": "Fets"}, "output": ["dashboardid"], "selectPages": "extend"})
    if not tableaux:
        return "le tableau « Fets » est introuvable, il reste à compléter à la main"
    ajouts = 0
    for page in tableaux[0]["pages"]:
        for w in page["widgets"]:
            if w["type"] != "honeycomb":
                continue
            hotes = [c for c in w["fields"] if c["name"].startswith("hostids.")]
            if hotes and all(str(c["value"]) != hote for c in hotes):
                w["fields"].append({"type": 3, "name": f"hostids.{len(hotes)}", "value": hote})
                ajouts += 1
    if ajouts:
        api("dashboard.update", {"dashboardid": tableaux[0]["dashboardid"], "pages": tableaux[0]["pages"]})
    return f"{ajouts} cadre(s) complété(s) dans le tableau « Fets »"


mdp = getpass.getpass("Mot de passe Zabbix de l'utilisateur Admin (rien ne s'affiche) : ")
try:
    jeton = api("user.login", {"username": "Admin", "password": mdp})
except Refus as e:
    sys.exit(str(e) + "\nRien n'est modifié.")
try:
    existant = api("host.get", {"filter": {"host": HOTE}, "output": ["hostid"]})
    if existant:
        hote = existant[0]["hostid"]
        print("FusionPBX est déjà dans Zabbix : je vérifie seulement le tableau.")
    else:
        hote = creer_hote()
        try:
            remplir_hote(hote)
        except BaseException:
            api("host.delete", [hote])
            print("L'ajout a échoué : j'ai tout retiré, Zabbix est comme avant.")
            raise
        print("FusionPBX est ajouté.")
    print("Tableau :", completer_tableau(hote))
except Refus as e:
    sys.exit(str(e))
finally:
    api("user.logout", [])
print("C'est prêt : les premières mesures arrivent dans une à deux minutes.")
