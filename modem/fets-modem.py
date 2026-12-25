#!/usr/bin/python3 -I
"""Répond aux appels du modem logiciel (dmodemd) et relie chaque appel à pppd. Un appel à la fois."""
import json, os, pty, re, select, signal, subprocess, sys, termios, time, tty

INIT = ["ATZ", "ATE0Q0V1X3", "ATS2=255", "AT+VCID=1", "ATS0=1"]  # S2=255 : « +++ » dans les données ne coupe pas
# Par numéro d'appel : /etc/fets-modem/<n>.env donne le modem et les options propres (adresses, DNS)
MODEM = "/dev/ttyDM" + sys.argv[1]
PPPD = ["/usr/sbin/pppd", "file", "/etc/ppp/options.fets-modem"] + os.environ["PPP_OPTIONS"].split()

# À 1200 bit/s et moins, un paquet met plusieurs secondes à passer : on répète moins vite, en petits paquets
LENT = ("lcp-restart 12 ipcp-restart 12 chap-restart 12 pap-restart 12 chap-timeout 90 ipcp-max-configure 20 "
        "lcp-echo-interval 60 lcp-echo-failure 10 mtu 296 mru 296").split()
VEILLE = int(os.environ.get("VEILLE", 300))  # secondes sans nouvelles du FreePBX avant de relancer dmodemd


def dire(*texte):
    print(*texte, flush=True)


def vitesse(fd, valeur):
    a = termios.tcgetattr(fd)
    a[4] = a[5] = valeur
    termios.tcsetattr(fd, termios.TCSANOW, a)


def lire(fd, delai):
    if select.select([fd], [], [], delai)[0]:
        return os.read(fd, 4096)
    return b""


def commande(fd, texte):
    os.write(fd, texte.encode() + b"\r")
    recu, fin = b"", time.monotonic() + 5
    while time.monotonic() < fin:
        recu += lire(fd, 0.5)
        if b"OK\r" in recu or b"ERROR\r" in recu or b"NO CARRIER\r" in recu:
            break
    if b"OK\r" not in recu:
        raise OSError(f"le modem refuse {texte} : {recu!r}")


def raccrocher(fd):
    """Baisse DTR (vitesse 0), comme le demande la documentation de dmodemd."""
    vitesse(fd, termios.B0)
    os.write(fd, b"\r")
    time.sleep(2)
    while lire(fd, 0.1):
        pass
    vitesse(fd, termios.B115200)


def preparer(fd):
    """Raccroche et règle le modem. Un appel arrivé entre-temps répond NO CARRIER : on recommence."""
    for reste in range(5, -1, -1):
        raccrocher(fd)
        try:
            for c in INIT:
                commande(fd, c)
            return
        except OSError:
            if not reste:
                raise


def ecrire(fd, donnees):
    while donnees:
        donnees = donnees[os.write(fd, donnees):]


def paquets_sip():
    """Nombre de paquets SIP reçus du FreePBX, compté par le pare-feu."""
    r = subprocess.run(["/usr/sbin/nft", "-j", "list", "counter", "inet", "fets", "sip" + os.environ["SIP_PORT"]],
                       capture_output=True, check=True)
    return next(x["counter"]["packets"] for x in json.loads(r.stdout)["nftables"] if "counter" in x)


def session(fd, debit):
    """Relaie les octets entre le modem et pppd, jusqu'à la fin de l'un des deux."""
    maitre, esclave = pty.openpty()
    tty.setraw(esclave)
    p = subprocess.Popen(PPPD + (LENT if 0 < debit <= 1200 else []) + [os.ttyname(esclave)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL)  # pppd écrit déjà dans le journal
    fin = b""
    try:
        while p.poll() is None:
            for source in select.select([fd, maitre], [], [], 1)[0]:
                donnees = os.read(source, 2048)
                if source == maitre:
                    ecrire(fd, donnees)
                    continue
                # Le client échappe CR et LF (asyncmap) : ce texte ne peut venir que du modem
                fin = (fin + donnees)[-40:]
                if b"\r\nNO CARRIER\r\n" in fin:
                    dire("Le client a raccroché")
                    return
                ecrire(maitre, donnees)
        dire("pppd s'est arrêté, code", p.returncode)
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        os.close(esclave)
        os.close(maitre)


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    fd = os.open(MODEM, os.O_RDWR | os.O_NOCTTY)
    tty.setraw(fd)
    vitesse(fd, termios.B115200)
    while True:
        preparer(fd)
        dire("Prêt, en attente d'un appel")
        recu = b""
        vus, depuis = paquets_sip(), time.monotonic()
        while True:
            recu = (recu + lire(fd, 30))[-400:]
            if (n := paquets_sip()) != vus:
                vus, depuis = n, time.monotonic()
            elif time.monotonic() - depuis > VEILLE:
                dire("Plus de nouvelles du FreePBX : le modem se réenregistre")
                subprocess.run(["systemctl", "--no-block", "restart", f"dmodemd@{sys.argv[1]}"])
                return
            if m := re.search(rb"NMBR *= *(\S+)", recu):
                dire("Appel de", m[1].decode(errors="replace"))
                recu = recu[m.end():]
            if m := re.search(rb"CONNECT *(\d*)[^\r\n]*\r\n", recu):
                dire(m[0].decode(errors="replace").strip())
                session(fd, int(m[1] or 0))
                break
            if b"NO CARRIER" in recu or b"ERROR" in recu:
                dire("Appel sans connexion")
                break


if __name__ == "__main__":
    main()
