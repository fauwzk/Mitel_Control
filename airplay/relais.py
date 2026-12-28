"""Relais entre shairport-sync et le FreePBX.

/musique     son continu (WAV 44,1 kHz stéréo) : la musique, ou une annonce quand rien ne joue
/evenements  « musique » ou « silence » à chaque changement (et à la connexion),
             « debut » quand la musique commence après une vraie pause,
             « titre {...} » (JSON : titre, artiste) à chaque nouveau morceau
"""
import base64, http.server, json, os, queue, re, struct, threading, time, wave

FIFO = "/flux/audio"
INFOS = "/flux/infos"           # métadonnées de shairport-sync
CLIENTS = set(os.environ.get("CLIENTS", "").split(",")) | {"127.0.0.1"}
PORT = 8069
PAS = 0.05                      # secondes par bloc
BLOC = int(44100 * PAS) * 4
RESERVE = BLOC * 10             # 0,5 s d'avance avant de jouer
MAXI = BLOC * 20                # 1 s : au-delà, on saute le retard
PAUSE = 300                     # une reprise plus rapide n'est pas un nouveau « début »

with wave.open("/app/attente.wav") as w:
    assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (44100, 2, 2)
    ATTENTE = w.readframes(w.getnframes()) + bytes(44100 * 4 * 8)

auditeurs, guetteurs, verrou = set(), set(), threading.Lock()
etat = b"silence\n"
titre = b""


def diffuser(files, donnee):
    with verrou:
        for f in list(files):
            try:
                f.put_nowait(donnee)
            except queue.Full:
                files.discard(f)


def lire():
    global etat
    if not os.path.exists(FIFO):
        os.mkfifo(FIFO)
    os.chmod(FIFO, 0o666)
    fd = os.open(FIFO, os.O_RDWR | os.O_NONBLOCK)   # O_RDWR : jamais de fin de fichier
    tampon, joue, dernier, signale, recu, pos = bytearray(), False, 0.0, False, 0, 0
    suivant = time.monotonic()
    while True:
        maintenant = time.monotonic()
        try:
            while True:
                d = os.read(fd, 65536)
                tampon += d
                if maintenant - dernier > PAUSE or not dernier:
                    signale, recu = False, 0
                dernier, recu = maintenant, recu + len(d)
        except BlockingIOError:
            pass
        if not signale and recu > BLOC * 40:        # 2 s de musique reçues
            signale = True
            diffuser(guetteurs, b"debut\n")
            print("debut", flush=True)
        nouveau = b"musique\n" if signale and maintenant - dernier < 8 else b"silence\n"
        if nouveau != etat:
            etat = nouveau
            diffuser(guetteurs, etat)
            if titre and etat == b"musique\n":
                diffuser(guetteurs, titre)      # reprise du même morceau : le titre n'est pas renvoyé
        if len(tampon) > MAXI:
            del tampon[:len(tampon) - RESERVE - (len(tampon) - RESERVE) % 4]
        if not joue and len(tampon) >= RESERVE:
            joue = True
        if joue and len(tampon) >= BLOC:
            sortie = bytes(tampon[:BLOC])
            del tampon[:BLOC]
            pos = 0
        else:
            joue = False
            if dernier and maintenant - dernier < 8:
                sortie = bytes(BLOC)
            else:
                sortie = ATTENTE[pos:pos + BLOC].ljust(BLOC, b"\0")
                pos = pos + BLOC if pos + BLOC < len(ATTENTE) else 0
        diffuser(auditeurs, sortie)
        suivant += PAS
        time.sleep(max(0, suivant - time.monotonic()))


def lire_infos():
    """Titre (minm) et artiste (asar), envoyés entre « mdst » et « mden » à chaque morceau."""
    global titre
    if not os.path.exists(INFOS):
        os.mkfifo(INFOS)
    os.chmod(INFOS, 0o666)
    fd = os.open(INFOS, os.O_RDWR)                  # O_RDWR : jamais de fin de fichier
    tampon, morceau = b"", {}
    while True:
        tampon += os.read(fd, 65536)
        while b"</item>" in tampon:
            item, tampon = tampon.split(b"</item>", 1)
            code = re.search(rb"<code>([0-9a-f]{8})</code>", item)
            if not code:
                continue
            code = bytes.fromhex(code[1].decode())
            if code == b"mdst":
                morceau = {}
            elif code in (b"minm", b"asar"):
                d = re.search(rb"<data[^>]*>([^<]*)", item)
                try:
                    texte = base64.b64decode(d[1]).decode("utf8", "replace") if d else ""
                except ValueError:
                    texte = ""
                morceau["titre" if code == b"minm" else "artiste"] = " ".join(texte.split())[:120]
            elif code == b"mden" and any(morceau.values()):
                nouveau = b"titre " + json.dumps(morceau).encode() + b"\n"
                if nouveau != titre:
                    titre = nouveau
                    diffuser(guetteurs, titre)
        tampon = tampon[-1000000:]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.client_address[0] not in CLIENTS:
            return self.send_error(403)
        if self.path not in ("/musique", "/evenements"):
            return self.send_error(404)
        musique = self.path == "/musique"
        files, attente = (auditeurs, 5) if musique else (guetteurs, 20)
        f = queue.Queue(200)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav" if musique else "text/plain")
        self.end_headers()
        if musique:
            self.wfile.write(b"RIFF\xff\xff\xff\xffWAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16) + b"data\xff\xff\xff\xff")
        with verrou:
            files.add(f)
            if not musique:
                f.put_nowait(etat)
                if titre and etat == b"musique\n":
                    f.put_nowait(titre)
        try:
            while f in files:
                try:
                    self.wfile.write(f.get(timeout=attente))
                except queue.Empty:
                    self.wfile.write(b"\n")
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with verrou:
                files.discard(f)

    def log_message(self, *a):
        pass


def surveiller(lecture):
    try:
        lecture()
    finally:
        os._exit(1)             # Docker relance le conteneur


os.chmod("/flux", 0o777)
for lecture in (lire, lire_infos):
    threading.Thread(target=surveiller, args=(lecture,), daemon=True).start()
http.server.ThreadingHTTPServer(("", PORT), Page).serve_forever()
