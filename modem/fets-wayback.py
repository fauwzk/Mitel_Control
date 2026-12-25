#!/usr/bin/python3
"""WaybackProxy, complété pour trouver plus de pages :

- http://annee choisit l'année (gardée après un redémarrage) et montre la vraie date des dernières pages ;
- une page absente ou en erreur dans l'archive est remplacée par sa bonne copie la plus proche ;
- http://recherche, et les recherches faites sur les vieux moteurs, interrogent l'index des sites archivés.
"""
import collections, datetime, html, json, os, re, socket, sys, threading, time, urllib.parse

sys.path.insert(0, "/opt/wayback")
import waybackproxy as wp

FICHIER = os.path.join(os.environ["STATE_DIRECTORY"], "annee")
PREMIERE = 1996  # début des archives
CDX = "https://web.archive.org/cdx/search/cdx?"
INDEX = "https://web.archive.org/__wb/search/anchor?"
ARCHIVE = re.compile(r"https?://web\.archive\.org/web/(\d+)([a-z]{2}_)?/(.+)", re.S)
OBJET = re.compile(r"\.(gif|jpe?g|png|bmp|ico|css|js|swf|class|jar|mid|wav|au|mp3|avi|mov)$", re.I)
MOTEURS = re.compile(r"(^|\.)(google|yahoo|altavista|lycos|excite|hotbot|infoseek|webcrawler|msn|live|bing|ask|"
                     r"askjeeves|voila|aol|alltheweb|looksmart|nomade|northernlight|dogpile|metacrawler|go)\.[a-z.]+$", re.I)
CHEMIN = re.compile(r"search|find|query|cgi|recherche|results|pursuit|/web$", re.I)
CHAMPS = ("q", "p", "query", "qt", "mt", "search", "s", "kw", "ask", "general", "as_q")

vues = collections.deque(maxlen=12)  # (adresse, date réelle)
copies = wp.LRUDict(maxduration=86400, maxsize=2048)  # (année, adresse) -> adresse archivée, ou "" si rien
verrou = threading.Lock()
places = threading.BoundedSemaphore(3)  # l'archive bloque ceux qui demandent trop vite


def valide(texte):
    return bool(re.fullmatch(r"\d{4}", texte)) and PREMIERE <= int(texte) <= datetime.date.today().year


def choisir(annee):
    wp.DATE = annee + "1201"
    wp.shared_state.date_cache.clear()
    wp.shared_state.availability_cache.clear()


class Http:
    """Passe les demandes à l'archive, et remplace une page manquante par sa meilleure copie."""

    def __init__(self, vrai):
        self.vrai = vrai
        # À part : une page en attente de sa copie garde déjà une connexion de l'autre réserve
        self.index = wp.urllib3.PoolManager(maxsize=4)

    def __getattr__(self, nom):
        return getattr(self.vrai, nom)

    def json(self, adresse):
        r = self.index.request("GET", adresse, timeout=15, retries=1)
        if r.status != 200:
            raise OSError(f"réponse {r.status}")
        return json.loads(r.data or b"[]")

    def proche(self, date, adresse):
        """Copie en bon état la plus proche de la date, ou None."""
        r = self.json(CDX + urllib.parse.urlencode({
            "url": adresse, "closest": date, "sort": "closest", "limit": 1, "output": "json",
            "filter": "statuscode:200", "fl": "timestamp,original"}))
        return r[1] if len(r) > 1 else None

    def remplacer(self, date, adresse, objet):
        cle = date[:4] + adresse
        with verrou:
            connu = copies.get(cle, None)
        if connu is not None:
            return connu
        essais = [adresse]
        if not objet:
            m = re.match(r"(https?://)(www\.)?([^/]+)(.*)", adresse, re.I | re.S)
            if m:
                essais.append(m[1] + ("" if m[2] else "www.") + m[3] + m[4])
            if "?" in adresse:
                essais.append(adresse.split("?")[0])
        trouve = ""
        with places:
            for essai in essais:
                try:
                    if t := self.proche(date, essai):
                        trouve = "/".join(t)
                        break
                except Exception as e:
                    print("[!] Copies introuvables pour", essai, ":", e, flush=True)
                    return ""  # panne passagère : on ne la retient pas
        with verrou:
            copies[cle] = trouve
        return trouve

    def urlopen(self, methode, adresse, **options):
        for attente in (2, 4, 0):
            r = self.vrai.urlopen(methode, adresse, **options)
            if r.status not in (429, 502, 503, 504) or "Link" in r.headers or not attente:
                break
            r.read()
            r.release_conn()
            time.sleep(attente)
        m = ARCHIVE.match(adresse)
        if not m:
            return r
        date, sorte, page = m[1], m[2] or "if_", m[3]
        objet = sorte == "im_" or bool(OBJET.search(page.split("?")[0]))
        if r.status in (403, 404) or (r.status >= 500 and "Link" in r.headers):
            if copie := self.remplacer(date, page, objet):
                jour, original = copie.split("/", 1)
                print("[+] Copie du", jour[:8], ":", original, flush=True)
                r.read()
                r.release_conn()
                adresse = f"https://web.archive.org/web/{jour}{sorte}/{original}"
                r = self.vrai.urlopen(methode, adresse, **options)
                m = ARCHIVE.match(adresse)
        if r.status == 200 and not objet and "html" in r.headers.get("Content-Type", ""):
            vues.appendleft((m[3], m[1]))
        return r


def reponse(titre, corps):
    corps = (f"<html><head><title>{titre}</title></head><body bgcolor=\"#FFFFFF\"><h1>{titre}</h1>{corps}"
             "</body></html>").encode("ascii", "xmlcharrefreplace")
    return (b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\nPragma: no-cache\r\nExpires: 0\r\n"
            b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(corps)) + corps


def formulaire(mots=""):
    return ('<form action="http://recherche/" method="get"><input type="text" name="q" size="30" '
            f'value="{html.escape(mots)}"> <input type="submit" value="Chercher un site"></form>')


def date_lisible(jour):
    return f"{jour[6:8]}/{jour[4:6]}/{jour[:4]}" if len(jour) >= 8 else jour


def page_annee(requete):
    """Traite « ?annee=1999 » et renvoie la page, en HTML lisible par les vieux navigateurs."""
    demande = urllib.parse.parse_qs(requete).get("annee", [""])[0]
    if valide(demande):
        choisir(demande)
        with open(FICHIER, "w") as f:
            f.write(demande)
        print("[-] Année choisie :", demande, flush=True)
        message = "<p><b>C'est fait. Tapez l'adresse d'un site.</b></p>"
    else:
        message = "<p><b>Année inconnue.</b></p>" if demande else ""
    actuelle = wp.DATE[:4]
    liens = " ".join(
        f"<b>[{a}]</b>" if str(a) == actuelle else f'<a href="http://annee/?annee={a}">{a}</a>'
        for a in range(PREMIERE, datetime.date.today().year + 1))
    dates = "".join(f"<li>{date_lisible(j)} : {html.escape(u[:70])}" for u, j in list(vues))
    return reponse(f"Année du web : {actuelle}", (
        f"{message}<p>{liens}</p>{formulaire()}"
        "<p>Si une page déjà vue ne change pas, cliquez sur Actualiser.</p>"
        + (f"<h3>Vraie date des dernières pages</h3><ul>{dates}</ul>" if dates else "")))


def page_recherche(mots):
    annee, mots = int(wp.DATE[:4]), mots.strip()[:100]
    if not mots:
        return reponse("Recherche", formulaire())
    print("[?] Recherche :", mots, flush=True)
    try:
        sites = wp.shared_state.http.json(INDEX + urllib.parse.urlencode({"q": mots}))
    except Exception as e:
        print("[!] Recherche impossible :", e, flush=True)
        return reponse("Recherche", formulaire(mots) + "<p>L'archive ne répond pas. Réessayez dans un instant.</p>")
    bons = [s for s in sites if int(s.get("first_captured") or 9999) <= annee]
    if not bons:  # au moins, les plus anciens d'abord
        sites.sort(key=lambda s: int(s.get("first_captured") or 9999))
    texte = formulaire(mots)
    if not sites:
        texte += "<p>Aucun site trouvé. Essayez avec un seul mot.</p>"
    elif not bons:
        texte += f"<p>Aucun de ces sites n'existait dans l'archive en {annee}. Une copie plus récente s'ouvrira.</p>"
    lignes = ""
    for s in (bons or sites)[:20]:
        nom = html.escape(str(s.get("display_name") or s.get("name") or ""))
        if nom:
            resume = html.escape(re.sub(r"<[^>]*>", "", str(s.get("ai_description") or ""))[:160])
            lignes += (f'<p><a href="http://{nom}/"><b>{nom}</b></a><br>{resume}<br>'
                       f'<small>Archivé de {s.get("first_captured")} à {s.get("last_captured")}</small></p>')
    return reponse(f"Recherche en {annee}", texte + lignes)


def mots_cherches(hote, cible):
    """Mots tapés dans http://recherche ou dans un vieux moteur, sinon None."""
    u = urllib.parse.urlsplit(cible)
    ici = re.fullmatch(r"recherche(\.\w+)?", hote, re.I)
    if not ici and not (MOTEURS.search(hote) and CHEMIN.search(u.path + "?" + hote.split(".")[0])):
        return None
    if OBJET.search(u.path):
        return None
    try:
        champs = urllib.parse.parse_qs(u.query, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        champs = urllib.parse.parse_qs(u.query, encoding="latin-1")
    champs = {k.lower(): v[0] for k, v in champs.items()}
    mots = next((champs[c] for c in CHAMPS if champs.get(c, "").strip()), None)
    return (mots or "") if ici else mots


class Handler(wp.Handler):
    def handle(self):
        self.request.settimeout(60)
        debut = self.request.recv(8192, socket.MSG_PEEK).decode("latin-1")
        ligne = debut.split("\r\n")[0].split(" ")
        hote = re.search(r"^host: *([^\s:]+)", debut, re.I | re.M)
        self.cible, self.hote = ligne[1] if len(ligne) > 1 else "", hote[1] if hote else ""
        if ligne[0] == "GET" and self.hote:
            requete = urllib.parse.urlsplit(self.cible).query
            if re.fullmatch(r"annee(\.\w+)?", self.hote, re.I):
                return self.rendre(lambda: page_annee(requete))
            mots = mots_cherches(self.hote, self.cible)
            if mots is not None:
                return self.rendre(lambda: page_recherche(mots))
        super().handle()

    def rendre(self, page):
        self.request.recv(8192)
        self.request.sendall(page())
        self.request.close()

    def handle_settings(self, query):  # http://web.archive.org : même page
        self.request.sendall(page_annee(query))
        self.request.close()

    def send_error_page(self, http_version, code, reason, extra=""):
        if code not in (403, 404, 412, 502, 504) or OBJET.search(self.cible.split("?")[0]):
            return super().send_error_page(http_version, code, reason, extra)
        hote = html.escape(self.hote)
        if code in (502, 504):
            titre, texte = "L'archive ne répond pas", "Cliquez sur Actualiser pour réessayer."
        elif code == 403:
            titre, texte = "Site retiré de l'archive", "Son propriétaire a demandé qu'il ne soit plus consultable."
        else:
            titre, texte = "Page jamais sauvegardée", "Aucune copie de cette page n'existe, à aucune date."
        mot = html.escape(re.sub(r"^www\d*\.|\.\w+$", "", self.hote))
        self.request.sendall(reponse(titre, (
            f'<p>{texte}</p><ul><li><a href="http://{hote}/">Accueil de {hote}</a>'
            f'<li><a href="http://annee/">Choisir une autre année</a></ul>{formulaire(mot)}'))
            .replace(b"200 OK", b"%d Erreur" % code, 1))
        self.request.close()


def main():
    try:
        with open(FICHIER) as f:
            annee = f.read().strip()
        if valide(annee):
            choisir(annee)
    except FileNotFoundError:
        pass
    print("[-] Date du web :", wp.DATE, flush=True)
    wp.shared_state.http = Http(wp.urllib3.PoolManager(maxsize=8, block=True))
    wp.ThreadingTCPServer.allow_reuse_address = True
    wp.ThreadingTCPServer.daemon_threads = True
    wp.ThreadingTCPServer((wp.HOST, wp.LISTEN_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
