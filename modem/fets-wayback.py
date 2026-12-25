#!/usr/bin/python3
"""WaybackProxy avec une page http://annee pour choisir l'année, gardée après un redémarrage."""
import datetime, os, re, socket, sys, urllib.parse

sys.path.insert(0, "/opt/wayback")
import waybackproxy as wp

FICHIER = os.path.join(os.environ["STATE_DIRECTORY"], "annee")
PREMIERE = 1996  # début des archives


def valide(texte):
    return bool(re.fullmatch(r"\d{4}", texte)) and PREMIERE <= int(texte) <= datetime.date.today().year


def choisir(annee):
    wp.DATE = annee + "1201"
    wp.shared_state.date_cache.clear()
    wp.shared_state.availability_cache.clear()


def page(requete):
    """Traite « ?annee=1999 » et renvoie la page, en HTML lisible par les vieux navigateurs."""
    demande = urllib.parse.parse_qs(requete).get("annee", [""])[0]
    if valide(demande):
        choisir(demande)
        with open(FICHIER, "w") as f:
            f.write(demande)
        print("[-] Année choisie :", demande, flush=True)
        message = "<p><b>C'est fait. Tapez l'adresse d'un site.</b></p>"
    else:
        message = "<p><b>Ann&eacute;e inconnue.</b></p>" if demande else ""
    actuelle = wp.DATE[:4]
    liens = " ".join(
        f"<b>[{a}]</b>" if str(a) == actuelle else f'<a href="/?annee={a}">{a}</a>'
        for a in range(PREMIERE, datetime.date.today().year + 1))
    corps = (
        "<html><head><title>Choisir l'ann&eacute;e</title></head><body bgcolor=\"#FFFFFF\">"
        f"<h1>Ann&eacute;e du web : {actuelle}</h1>{message}<p>{liens}</p>"
        "<p>Si une page d&eacute;j&agrave; vue ne change pas, cliquez sur Actualiser.</p></body></html>").encode("ascii")
    return (b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\nPragma: no-cache\r\nExpires: 0\r\n"
            b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(corps)) + corps


class Handler(wp.Handler):
    def handle(self):
        self.request.settimeout(60)
        debut = self.request.recv(8192, socket.MSG_PEEK)
        if re.search(rb"^host: *annee(\.\w+)?(:\d+)?\r?$", debut, re.I | re.M):
            cible = self.request.recv(8192).split(b" ")[1].decode("ascii", "replace")
            self.request.sendall(page(urllib.parse.urlparse(cible).query))
            self.request.close()
        else:
            super().handle()

    def handle_settings(self, query):  # http://web.archive.org : même page
        self.request.sendall(page(query))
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
    wp.ThreadingTCPServer.allow_reuse_address = True
    wp.ThreadingTCPServer.daemon_threads = True
    wp.ThreadingTCPServer((wp.HOST, wp.LISTEN_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
