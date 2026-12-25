#!/usr/bin/python3 -I
"""Ajoute à Zabbix la ligne fixe, les modems, le proxy, le Proxmox, les sauvegardes, fets-host et Internet, avec trois pages
au tableau « Fets ». À relancer sans risque : ce qui existe est gardé."""
import getpass, json, sys, urllib.request

ADRESSE = "http://127.0.0.1:" + (sys.argv[1] if len(sys.argv) > 1 else "8068") + "/api_jsonrpc.php"
PBX, SPA, MODEM, IP = "FreePBX", "SPA8800", "Serveur modem", "10.19.13.253"
PROXMOX, FETS, INTERNET = "Proxmox", "fets-host", "Internet"
STOCKAGES = {"local": "système", "local-lvm": "machines", "hetzner-sftp": "Hetzner"}
MODEMS = {"1001": "Internet", "1002": "web d'autrefois", "1003": "Internet et maison"}
VERT, ORANGE, ROUGE, BLEU, GRIS = "2E7D32", "EF6C00", "C62828", "1565C0", "616161"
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


class Hote:
    """Un hôte et ses éléments : ce qui existe déjà est gardé tel quel."""
    def __init__(self, nom):
        h = api("host.get", {"filter": {"host": nom}, "output": ["hostid"], "selectInterfaces": ["interfaceid", "type"]})
        if not h:
            raise Refus(f"L'hôte « {nom} » est introuvable dans Zabbix.")
        self.nom, self.id = nom, h[0]["hostid"]
        self.interface = next((i["interfaceid"] for i in h[0]["interfaces"] if i["type"] == "1"), None)
        self.elements = {i["key_"]: i["itemid"] for i in api("item.get", {"hostids": self.id, "output": ["itemid", "key_"]})}

    def carte(self, nom, valeurs):
        existe = api("valuemap.get", {"hostids": self.id, "filter": {"name": nom}, "output": ["valuemapid"]})
        return existe[0]["valuemapid"] if existe else api("valuemap.create", {
            "hostid": self.id, "name": nom, "mappings": [{"type": 0, "value": str(v), "newvalue": t} for v, t in valeurs.items()]})["valuemapids"][0]

    def element(self, cle, nom, **p):
        if cle not in self.elements:
            self.elements[cle] = api("item.create", {"hostid": self.id, "name": nom, "key_": cle, **p})["itemids"][0]
        return self.elements[cle]

    def releve(self, cle, nom):
        return self.element(cle, nom, type=0, value_type=4, delay="15s", history="0", timeout="15s", interfaceid=self.interface)

    def valeur(self, maitre, cle, nom, chemin, unite="", carte=None, garder="1m", avant=(), **p):
        """Élément tiré du relevé ; « garder » : sans changement, une valeur par minute suffit."""
        suite = [etape(12, chemin), *avant] + ([etape(20, garder)] if garder else [])
        return self.element(cle, nom, type=18, master_itemid=maitre, delay="0", units=unite, history="31d", preprocessing=suite,
                            **{"value_type": 3, **({"valuemapid": carte} if carte else {}), **p})

    def alerte(self, nom, expression, gravite=3):
        if not api("trigger.get", {"hostids": self.id, "filter": {"description": nom}, "output": ["triggerid"]}):
            api("trigger.create", {"description": nom, "priority": gravite, "expression": expression})


def ligne_fixe(h):
    r = h.releve("ligne.fixe", "Ligne fixe : relevé")
    etat = h.carte("Ligne fixe", {0: "Libre", 1: "Appel reçu", 2: "Appel émis"})
    nuit = h.carte("Mode nuit", {0: "Coupé", 1: "Jour", 2: "Nuit"})
    h.valeur(r, "ligne.etat", "Ligne fixe : état de l'appel", "$.etat", carte=etat)
    h.valeur(r, "ligne.duree", "Ligne fixe : durée de l'appel", "$.duree", "uptime")
    h.valeur(r, "ligne.recus", "Ligne fixe : appels reçus aujourd'hui", "$.recus")
    h.valeur(r, "ligne.duree_recus", "Ligne fixe : temps en appels reçus aujourd'hui", "$.duree_recus", "uptime")
    h.valeur(r, "ligne.emis", "Ligne fixe : appels émis aujourd'hui", "$.emis")
    h.valeur(r, "ligne.duree_emis", "Ligne fixe : temps en appels émis aujourd'hui", "$.duree_emis", "uptime")
    h.valeur(r, "ligne.dernier", "Ligne fixe : dernier appel reçu", "$.dernier", "unixtime")
    h.valeur(r, "ligne.nuit", "Ligne fixe : mode nuit", "$.nuit", carte=nuit)
    h.valeur(r, "ligne.messages", "Ligne fixe : nouveaux messages au répondeur", "$.messages")
    h.alerte("Ligne fixe occupée depuis plus de 2 heures", f"min(/{h.nom}/ligne.etat,2h)>0")
    h.alerte("Ligne fixe : plus de relevé", f"nodata(/{h.nom}/ligne.etat,10m)=1")


def creer(nom, ip, sans_interfaces="", modeles=("ICMP Ping", "Linux by Zabbix agent")):
    """« sans_interfaces » : liaisons réseau à ignorer, celles qui vont et viennent."""
    if api("host.get", {"filter": {"host": nom}, "output": ["hostid"]}):
        return Hote(nom)
    groupes = api("hostgroup.get", {"filter": {"name": "Téléphonie"}, "output": ["groupid"]})
    groupe = groupes[0]["groupid"] if groupes else api("hostgroup.create", {"name": "Téléphonie"})["groupids"][0]
    trouves = api("template.get", {"filter": {"host": list(modeles)}, "output": ["templateid"]}) if modeles else []
    if len(trouves) != len(modeles):
        raise Refus("Modèles « ICMP Ping » ou « Linux by Zabbix agent » introuvables.")
    api("host.create", {
        "host": nom, "groups": [{"groupid": groupe}], "templates": trouves,
        "interfaces": [{"type": 1, "main": 1, "useip": 1, "ip": ip, "dns": "", "port": "10050"}],
        "macros": [{"macro": "{$NET.IF.IFNAME.NOT_MATCHES}", "value": sans_interfaces}] if sans_interfaces else []})
    h = Hote(nom)
    couper(h, "system.sw.packages.get")  # sinon une alerte à chaque mise à jour
    return h


def couper(h, *cles):
    for i in api("item.get", {"hostids": h.id, "output": ["itemid"], "filter": {"status": 0, "key_": list(cles)}}):
        api("item.update", {"itemid": i["itemid"], "status": 1})


def serveur_modem(h):
    h.element("lxc.memory.total", "Mémoire du conteneur : totale", type=0, value_type=3, units="B", delay="1m", interfaceid=h.interface)
    h.element("lxc.memory.available", "Mémoire du conteneur : disponible", type=0, value_type=3, units="B", delay="30s", interfaceid=h.interface)
    h.element("lxc.memory.util", "Mémoire du conteneur : utilisée", type=15, value_type=0, units="%", delay="30s",
              params="100-100*last(//lxc.memory.available)/last(//lxc.memory.total)")
    r = h.releve("modem.releve", "Modems et proxy : relevé")
    marche = h.carte("Service", {0: "Arrêt", 1: "OK"})
    ligne = h.carte("Modem", {0: "Libre", 1: "Appel"})
    debit = [etape(10), etape(1, "8")]
    for n, nom in MODEMS.items():
        def v(cle, texte, *a, **k):
            h.valeur(r, f"modem.{cle}[{n}]", f"Modem {n} ({nom}) : {texte}", f"$.modems['{n}'].{cle}", *a, **k)
        v("service", "service", carte=marche)
        v("connecte", "ligne", carte=ligne)
        v("vitesse", "vitesse", "bps")
        v("duree", "durée de l'appel", "uptime")
        v("volume", "volume du jour", "B")
        v("appels", "appels du jour")
        v("echecs", "appels sans connexion")
        v("refus", "mots de passe refusés")
        v("descente", "débit descendant", "bps", garder=None, avant=debit, value_type=0)
        v("montee", "débit montant", "bps", garder=None, avant=debit, value_type=0)
        h.alerte(f"Modem {n} arrêté", f"max(/{MODEM}/modem.service[{n}],5m)=0")
        h.alerte(f"Modem {n} : 5 mots de passe refusés aujourd'hui", f"last(/{MODEM}/modem.refus[{n}])>=5")
    for cle, texte, p in (
            ("repond", "service", {"carte": marche}), ("dns", "noms de sites (DNS)", {"carte": marche}),
            ("temps", "temps de réponse", {"unite": "s", "value_type": 0}), ("annee", "année choisie", {}),
            ("pages", "pages et images du jour", {}), ("recherches", "recherches du jour", {}),
            ("remplacees", "copies d'une autre date", {}), ("absentes", "pages absentes de l'archive", {}),
            ("pannes", "erreurs de l'archive", {})):
        h.valeur(r, f"proxy.{cle}", f"Web d'autrefois : {texte}", f"$.proxy.{cle}", **p)
    h.alerte("Proxy du web d'autrefois arrêté", f"max(/{MODEM}/proxy.repond,5m)=0")
    h.alerte("Noms de sites du web d'autrefois en panne", f"max(/{MODEM}/proxy.dns,5m)=0")
    h.alerte("Archive.org répond mal : 10 erreurs en une heure", f"last(/{MODEM}/proxy.pannes)-min(/{MODEM}/proxy.pannes,1h)>=10", 2)
    h.alerte("Serveur modem : plus de relevé", f"nodata(/{MODEM}/proxy.repond,10m)=1")
    h.alerte("Mémoire du serveur modem presque pleine", f"min(/{MODEM}/lxc.memory.util,5m)>90")
    # Mémoire vue par le modèle : parfois celle du Proxmox
    couper(h, "system.sw.packages.get", "vm.memory.size[pavailable]", "vm.memory.size[total]", "vm.memory.util", "vm.memory.size[available]")


def liste(h, maitre, cle, nom, chemin, prototype, carte, alerte, expression):
    """Un élément et une alerte par entrée d'une liste du relevé (machines, services)."""
    if cle in {r["key_"] for r in api("discoveryrule.get", {"hostids": h.id, "output": ["key_"]})}:
        return
    regle = api("discoveryrule.create", {
        "hostid": h.id, "name": nom, "key_": cle, "type": 18, "master_itemid": maitre, "delay": "0",
        "lifetime_type": 0, "lifetime": "7d", "enabled_lifetime_type": 2, "preprocessing": [etape(12, chemin)],
        "lld_macro_paths": [{"lld_macro": "{#ID}", "path": "$.id"}, {"lld_macro": "{#NOM}", "path": "$.nom"}]})["itemids"][0]
    api("itemprototype.create", {
        "hostid": h.id, "ruleid": regle, "name": prototype, "key_": f"{cle}.etat[{{#ID}}]", "type": 18, "master_itemid": maitre, "delay": "0",
        "value_type": 3, "history": "31d", "valuemapid": carte,
        "preprocessing": [etape(12, f"{chemin}[?(@.id=='{{#ID}}')].etat.first()"), etape(20, "1m")]})
    api("triggerprototype.create", {"description": alerte, "priority": 3, "expression": expression.format(f"/{h.nom}/{cle}.etat[{{#ID}}]")})


def proxmox(h):
    marche = h.carte("Service", {0: "Arrêt", 1: "OK"})
    r = h.element("proxmox.releve", "Proxmox : relevé", type=0, value_type=4, delay="1m", history="0", timeout="20s", interfaceid=h.interface)
    for cle, texte, p in (
            ("sain", "santé", {"carte": marche}), ("temperature", "température", {"unite": "°C"}), ("usure", "usure", {"unite": "%"}),
            ("erreurs", "erreurs de lecture", {}), ("coupures", "coupures brutales", {})):
        h.valeur(r, f"disque.{cle}", f"Disque : {texte}", f"$.disque.{cle}", garder="10m", **p)
    h.valeur(r, "cpu.temperature", "Processeur : température", "$.cpu_temperature", "°C", garder=None, value_type=0)
    for s, nom in STOCKAGES.items():
        h.valeur(r, f"stockage.util[{s}]", f"Stockage {nom} : utilisé", f"$.stockages['{s}'].util", "%", garder="10m", value_type=0)
        h.valeur(r, f"stockage.actif[{s}]", f"Stockage {nom} : accès", f"$.stockages['{s}'].actif", carte=marche)
        h.alerte(f"Stockage {nom} rempli à plus de 90 %", f"last(/{h.nom}/stockage.util[{s}])>90")
        h.alerte(f"Stockage {nom} inaccessible", f"max(/{h.nom}/stockage.actif[{s}],15m)=0")
    liste(h, r, "machine", "Machines", "$.machines", "Machine {#ID} {#NOM} : état",
          h.carte("Machine", {0: "Devrait tourner", 1: "Arrêtée", 2: "En marche"}), "Machine {#NOM} arrêtée", "max({},10m)=0")
    v = h.element("proxmox.sauvegardes", "Sauvegardes : relevé", type=0, value_type=4, delay="10m", history="0", timeout="20s", interfaceid=h.interface)
    for cle, texte, p in (
            ("ok", "résultat", {"carte": h.carte("Sauvegarde", {0: "Échec", 1: "OK"})}), ("fin", "dernière", {"unite": "unixtime"}),
            ("duree", "durée", {"unite": "uptime"}), ("machines", "machines sauvegardées", {}), ("taille", "taille totale", {"unite": "B"}),
            ("absentes", "machines sans sauvegarde récente", {}), ("resultat", "message", {"value_type": 1}),
            ("noms_absentes", "noms des machines sans sauvegarde récente", {"value_type": 1})):
        h.valeur(v, f"sauvegarde.{cle}", f"Sauvegardes : {texte}", f"$.{cle}", garder="1h", **p)
    n = h.nom
    h.alerte("Sauvegarde du Proxmox en échec", f"last(/{n}/sauvegarde.ok)=0")
    h.alerte("Pas de sauvegarde du Proxmox depuis plus de 30 heures", f"now()-last(/{n}/sauvegarde.fin)>30h")
    h.alerte("Des machines n'ont pas de sauvegarde récente", f"min(/{n}/sauvegarde.absentes,12h)>0 and last(/{n}/sauvegarde.absentes,#1:now-12h)>0")  # une machine neuve attend sa première nuit
    h.alerte("Sauvegardes : plus de relevé", f"nodata(/{n}/sauvegarde.ok,3h)=1")
    h.alerte("Disque du Proxmox en mauvaise santé", f"last(/{n}/disque.sain)=0 or last(/{n}/disque.erreurs)>0 or last(/{n}/disque.usure)>=90", 4)
    h.alerte("Disque du Proxmox trop chaud", f"min(/{n}/disque.temperature,30m)>=75")
    h.alerte("Processeur du Proxmox trop chaud", f"min(/{n}/cpu.temperature,10m)>=90")
    h.alerte("Le Proxmox a été coupé brutalement", f"last(/{n}/disque.coupures)>min(/{n}/disque.coupures,1h)", 2)


def fets_host(h):
    r = h.element("services.releve", "Services : relevé", type=0, value_type=4, delay="30s", history="0", timeout="15s", interfaceid=h.interface)
    liste(h, r, "service", "Services", "$.services", "Service {#NOM} : état", h.carte("Service", {0: "Arrêt", 1: "OK"}),
          "{#NOM} arrêté sur fets-host", "max({},5m)=0")


def internet(h):
    etat = h.carte("Accès", {0: "Coupé", 1: "OK"})
    for cle, nom in (("icmpping[1.1.1.1]", "Cloudflare : réponse"), ("icmpping[9.9.9.9]", "Quad9 : réponse"), ("icmpping[10.19.0.1]", "Routeur : réponse")):
        h.element(cle, nom, type=3, value_type=3, delay="30s", history="31d", valuemapid=etat, interfaceid=h.interface)
    h.element("icmppingsec[1.1.1.1]", "Internet : temps de réponse", type=3, value_type=0, units="s", delay="30s", history="31d", interfaceid=h.interface)
    h.element("net.tcp.service.perf[tcp,discord.com,443]", "Discord : temps de connexion", type=3, value_type=0, units="s", delay="1m",
              history="31d", interfaceid=h.interface)
    # Coupé seulement si les deux adresses se taisent
    h.element("internet.etat", "Internet : état", type=15, value_type=3, delay="30s", history="31d", valuemapid=etat,
              params="max(last(//icmpping[1.1.1.1]),last(//icmpping[9.9.9.9]))")
    h.element("discord.etat", "Discord : état", type=15, value_type=3, delay="1m", history="31d", valuemapid=etat,
              params="last(//net.tcp.service.perf[tcp,discord.com,443])>0")
    n = h.nom
    h.alerte("Routeur injoignable", f"max(/{n}/icmpping[10.19.0.1],3m)=0", 4)
    h.alerte("Internet coupé", f"max(/{n}/internet.etat,3m)=0 and last(/{n}/icmpping[10.19.0.1])=1", 4)
    h.alerte("Discord injoignable", f"max(/{n}/discord.etat,5m)=0 and min(/{n}/internet.etat,5m)=1")
    h.alerte("Internet lent", f"avg(/{n}/icmppingsec[1.1.1.1],15m)>0.15", 2)


def calmer_charge(*noms):
    """Un conteneur montre la charge de tout le Proxmox, divisée par ses seuls cœurs : fausses alertes."""
    macro = "{$LOAD_AVG_PER_CPU.MAX.WARN}"
    for h in api("host.get", {"filter": {"host": noms}, "output": ["hostid"]}):
        if not api("usermacro.get", {"hostids": h["hostid"], "filter": {"macro": macro}, "output": ["value"]}):
            api("usermacro.create", {"hostid": h["hostid"], "macro": macro, "value": "10"})


def cadre(element, nom, x, y, l=12, seuils=(), taille=35, decimales=0, h=3):
    champs = [(0, "rf_rate", 10), (4, "itemid.0", element), (0, "show.0", 2), (0, "value_size", taille), (0, "decimal_places", decimales)]
    for i, (seuil, couleur) in enumerate(seuils):
        champs += [(1, f"thresholds.{i}.threshold", str(seuil)), (1, f"thresholds.{i}.color", couleur)]
    return widget("item", nom, x, y, l, h, champs)


def widget(type_, nom, x, y, l, h, champs):
    return {"type": type_, "name": nom, "x": x, "y": y, "width": l, "height": h,
            "fields": [{"type": t, "name": n, "value": v} for t, n, v in champs]}


def courbe(nom, x, y, series, ref):
    champs = [(0, "rf_rate", 30), (1, "time_period.from", "now-24h"), (1, "time_period.to", "now"), (0, "righty", 0),
              (0, "legend", int(len(series) < 3)), (0, "legend_lines", min(len(series), 3)), (1, "reference", ref)]
    for i, (element, couleur) in enumerate(series):
        champs += [(0, f"ds.{i}.dataset_type", 0), (4, f"ds.{i}.itemids.0", element), (1, f"ds.{i}.color.0", couleur),
                   (0, f"ds.{i}.fill", 3), (0, f"ds.{i}.width", 2)]
    return widget("svggraph", nom, x, y, 36, 5, champs)


def jauge(element, nom, x, y, l=12):
    champs = [(0, "rf_rate", 30), (4, "itemid.0", element), (1, "min", "0"), (1, "max", "100"), (0, "decimal_places", 0), (0, "show.0", 2), (0, "show.1", 5)]
    for i, (seuil, couleur) in enumerate([(0, VERT), (75, ORANGE), (90, ROUGE)]):
        champs += [(1, f"thresholds.{i}.threshold", str(seuil)), (1, f"thresholds.{i}.color", couleur)]
    return widget("gauge", nom, x, y, l, 3, champs)


def alveoles(h, nom, x, y, l, motif, regex, seuils):
    champs = [(0, "rf_rate", 30), (3, "hostids.0", h.id), (1, "items.0", motif), (0, "show.0", 1), (1, "primary_label_color", "FFFFFF"),
              (0, "primary_label_size_type", 1), (0, "primary_label_size", 19),  # taille fixe : aucun nom coupé
              (1, "primary_label", '{{ITEM.NAME}.regsub("' + regex + '","\\1")}')]
    for i, (seuil, couleur) in enumerate(seuils):
        champs += [(1, f"thresholds.{i}.threshold", str(seuil)), (1, f"thresholds.{i}.color", couleur)]
    return widget("honeycomb", nom, x, y, l, 5, champs)


def problemes(x, y, l, *hotes):
    return widget("problems", "Problèmes en cours", x, y, l, 4, [(0, "rf_rate", 30)] + [(3, f"hostids.{i}", h.id) for i, h in enumerate(hotes)])


def page_ligne(p, s):
    e, compte = p.elements, [(0, GRIS), (1, BLEU)]
    w = [cadre(e["ligne.etat"], "Ligne", 0, 0, seuils=[(0, VERT), (1, BLEU)], taille=30),
         cadre(e["ligne.duree"], "Durée de l'appel", 12, 0),
         cadre(e["ligne.nuit"], "Mode nuit", 24, 0, seuils=[(0, GRIS), (1, VERT), (2, BLEU)]),
         cadre(e["ligne.messages"], "Messages reçus", 36, 0, seuils=[(0, GRIS), (1, ORANGE)]),
         cadre(e["ligne.recus"], "Appels reçus", 0, 3, seuils=compte),
         cadre(e["ligne.duree_recus"], "Temps en appels reçus", 12, 3),
         cadre(e["ligne.emis"], "Appels émis", 24, 3, seuils=compte),
         cadre(e["ligne.duree_emis"], "Temps en appels émis", 36, 3),
         cadre(e["ligne.dernier"], "Dernier appel reçu", 48, 3, 24, taille=25),
         courbe("Occupation de la ligne (24 h)", 0, 6, [(e["ligne.etat"], "42A5F5")], "LIGNA")]
    if "spa.line1.voltage" in s.elements:
        w += [cadre(s.elements["spa.line1.voltage"], "Tension de la ligne", 48, 0),
              courbe("Tension de la ligne (24 h)", 36, 6, [(s.elements["spa.line1.voltage"], "66BB6A")], "LIGNB")]
    if "spa.line1.current" in s.elements:
        w.append(cadre(s.elements["spa.line1.current"], "Courant de la ligne", 60, 0))
    return {"name": "Ligne fixe", "widgets": w + [problemes(0, 11, 72, p, s)]}


def page_modems(h):
    e, w, marche = h.elements, [], [(0, ROUGE), (1, VERT)]
    for i, (n, nom) in enumerate(MODEMS.items()):
        y = 3 * i
        w += [cadre(e[f"modem.service[{n}]"], f"{n} : service", 0, y, 10, marche, 25),
              cadre(e[f"modem.connecte[{n}]"], f"{n} {nom}", 10, y, 14, [(0, GRIS), (1, BLEU)], 30),
              cadre(e[f"modem.vitesse[{n}]"], "Vitesse", 24, y, 12, decimales=1),
              cadre(e[f"modem.duree[{n}]"], "Durée de l'appel", 36, y),
              cadre(e[f"modem.appels[{n}]"], "Appels du jour", 48, y),
              cadre(e[f"modem.volume[{n}]"], "Volume du jour", 60, y, decimales=1)]
    w += [cadre(e["proxy.repond"], "Proxy", 0, 9, 10, marche, 25), cadre(e["proxy.annee"], "Année du web", 10, 9, 14),
          cadre(e["proxy.pages"], "Pages du jour", 24, 9), cadre(e["proxy.recherches"], "Recherches", 36, 9),
          cadre(e["proxy.absentes"], "Absentes de l'archive", 48, 9),
          cadre(e["proxy.pannes"], "Erreurs de l'archive", 60, 9, seuils=[(0, VERT), (5, ORANGE), (20, ROUGE)]),
          courbe("Débit reçu (24 h) : bleu 1001, orange 1002, vert 1003", 0, 12,
                 [(e[f"modem.descente[{n}]"], c) for n, c in zip(MODEMS, ("42A5F5", "FFA726", "66BB6A"))], "MODMA"),
          courbe("Vitesse (24 h) : bleu 1001, orange 1002, vert 1003", 36, 12,
                 [(e[f"modem.vitesse[{n}]"], c) for n, c in zip(MODEMS, ("42A5F5", "FFA726", "66BB6A"))], "MODMB"),
          problemes(0, 17, 72, h)]
    return {"name": "Modems et web d'autrefois", "widgets": w}


def page_serveurs(p, f, i):
    e, marche = p.elements, [(0, ROUGE), (1, VERT)]
    return {"name": "Serveurs et sauvegardes", "widgets": [
        cadre(e["sauvegarde.ok"], "Sauvegarde", 0, 0, seuils=marche, taille=30),
        cadre(e["sauvegarde.fin"], "Dernière sauvegarde", 12, 0, 18, taille=22),
        cadre(e["sauvegarde.machines"], "Machines", 30, 0, 10),
        cadre(e["sauvegarde.absentes"], "Sans sauvegarde", 40, 0, 10, seuils=[(0, VERT), (1, ORANGE)]),
        cadre(e["disque.temperature"], "Disque", 50, 0, 11, seuils=[(0, VERT), (70, ORANGE), (75, ROUGE)], taille=30),
        cadre(e["cpu.temperature"], "Processeur", 61, 0, 11, seuils=[(0, VERT), (80, ORANGE), (90, ROUGE)], taille=30),
        jauge(e["system.cpu.util"], "Proxmox : processeur", 0, 3), jauge(e["vm.memory.util"], "Proxmox : mémoire", 12, 3),
        jauge(e["stockage.util[local-lvm]"], "Disque des machines", 24, 3), jauge(e["stockage.util[local]"], "Disque du système", 36, 3),
        jauge(e["stockage.util[hetzner-sftp]"], "Espace Hetzner", 48, 3), jauge(e["disque.usure"], "Usure du disque", 60, 3),
        alveoles(p, "Machines (gris = arrêtée exprès, rouge = devrait tourner)", 0, 6, 48, "Machine *: état", "^Machine [0-9]+ (.*) : état$",
                 [(0, ROUGE), (1, GRIS), (2, VERT)]),
        alveoles(f, "Services de fets-host", 48, 6, 24, "Service *: état", "^Service (.*) : état$", marche),
        cadre(i.elements["internet.etat"], "Internet", 0, 11, seuils=marche, taille=16, h=5),
        cadre(i.elements["discord.etat"], "Discord", 12, 11, seuils=marche, taille=16, h=5),
        cadre(i.elements["icmpping[10.19.0.1]"], "Routeur", 24, 11, seuils=marche, taille=16, h=5),
        courbe("Temps de réponse (24 h)", 36, 11, [(i.elements["icmppingsec[1.1.1.1]"], "42A5F5"),
               (i.elements["net.tcp.service.perf[tcp,discord.com,443]"], "AB47BC")], "SERVA"),
        problemes(0, 16, 72, p, f, i)]}


def completer_tableau(pages, *appareils):
    """Ajoute les pages et les appareils qui manquent, sans toucher au reste."""
    t = api("dashboard.get", {"filter": {"name": "Fets"}, "output": ["dashboardid"], "selectPages": "extend"})
    if not t:
        raise Refus("Le tableau « Fets » est introuvable.")
    actuelles = t[0]["pages"]
    noms, change = {p["name"] for p in actuelles}, False
    # Nos courbes déjà en place prennent leur dernière version (titre et légende)
    courbes = {f["value"]: w for p in pages for w in p["widgets"] for f in w["fields"] if f["name"] == "reference"}
    for p in actuelles:
        for w in p["widgets"]:
            champs = {c["name"]: str(c["value"]) for c in w["fields"]}
            neuve = courbes.get(champs.get("reference"))
            if neuve and neuve["name"] != w["name"]:
                w["name"], w["fields"], change = neuve["name"], neuve["fields"], True
            hotes = [v for n, v in champs.items() if n.startswith("hostids.")]
            if w["type"] == "honeycomb" and champs.get("items.0") == "ICMP ping" and hotes:
                for a in (a for a in appareils if a.id not in hotes):
                    w["fields"].append({"type": 3, "name": f"hostids.{len(hotes)}", "value": a.id})
                    hotes.append(a.id)
                    change = True
    nouvelles = [p for p in pages if p["name"] not in noms]
    if not nouvelles and not change:
        return "déjà complet"
    if not actuelles[0]["name"]:
        actuelles[0]["name"] = "Vue d'ensemble"
    # auto_start 0 : les pages ne défilent pas toutes seules
    api("dashboard.update", {"dashboardid": t[0]["dashboardid"], "auto_start": 0, "pages": actuelles + nouvelles})
    return f"{len(nouvelles)} page(s) ajoutée(s) au tableau « Fets »"


mdp = getpass.getpass("Mot de passe Zabbix de l'utilisateur Admin (rien ne s'affiche) : ")
try:
    jeton = api("user.login", {"username": "Admin", "password": mdp})
except Refus as e:
    sys.exit(str(e) + "\nRien n'est modifié.")
try:
    pbx, spa = Hote(PBX), Hote(SPA)
    ligne_fixe(pbx)
    print("Ligne fixe : fait.")
    # Les liaisons ppp, tap ou veth vont et viennent : pas d'alerte « interface coupée »
    modem = creer(MODEM, IP, "^(lo|ppp[0-9]+)$")
    serveur_modem(modem)
    calmer_charge(MODEM, "FusionPBX")
    print("Modems et proxy : fait.")
    pve = creer(PROXMOX, "10.19.255.1", "^(lo|tap.*|veth.*|fw.*|wg.*|tailscale.*|vmbr.*)$")
    proxmox(pve)
    print("Proxmox et sauvegardes : fait.")
    fets = creer(FETS, "10.19.13.254", "^(lo|docker.*|br-.*|veth.*)$")
    fets_host(fets)
    print("fets-host : fait.")
    net = creer(INTERNET, "1.1.1.1", modeles=())
    internet(net)
    print("Internet et Discord : fait.")
    pages = [page_ligne(pbx, spa), page_modems(modem), page_serveurs(pve, fets, net)]
    print("Tableau :", completer_tableau(pages, modem, pve, fets))
except Refus as e:
    sys.exit(f"{e}\nTu peux relancer la commande : ce qui est déjà ajouté sera gardé.")
finally:
    api("user.logout", [])
print("C'est prêt : les premières mesures arrivent dans une à deux minutes.")
