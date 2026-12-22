"""POST /transcrire avec un fichier WAV (16 kHz, mono, 16 bits) : répond {"texte", "duree", "calcul"}. GET /etat : modèle prêt."""
import http.server, io, json, os, threading, time, wave

import numpy as np
from faster_whisper import WhisperModel

MODELE, PORT = os.environ.get("MODELE", "small"), int(os.environ.get("PORT", "8071"))
CLIENTS = set(os.environ.get("CLIENTS", "").split(",")) | {"127.0.0.1"}
MAXI = 5_000_000
MOTS = os.environ.get("MOTS") or None     # noms propres à mieux reconnaître
print(f"chargement du modèle {MODELE}", flush=True)
modele = WhisperModel(MODELE, device="cpu", compute_type="int8", cpu_threads=4, download_root="/modele")
verrou = threading.Lock()


def lire(octets):
    with wave.open(io.BytesIO(octets)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise ValueError("format")
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


class Page(http.server.BaseHTTPRequestHandler):
    timeout = 20

    def repondre(self, code, d):
        corps = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if self.client_address[0] not in CLIENTS:
            return self.repondre(403, {"erreur": "client refusé"})
        self.repondre(200, {"modele": MODELE, "pret": True})

    def do_POST(self):
        taille = int(self.headers.get("Content-Length") or 0)
        if self.client_address[0] not in CLIENTS:
            return self.repondre(403, {"erreur": "client refusé"})
        if self.path != "/transcrire" or not 44 < taille <= MAXI:
            return self.repondre(400, {"erreur": "demande invalide"})
        octets = self.rfile.read(taille)
        try:
            son = lire(octets)
            with verrou:
                t = time.monotonic()
                segments, info = modele.transcribe(son, language="fr", beam_size=5, vad_filter=True, condition_on_previous_text=False, hotwords=MOTS)
                texte = " ".join(s.text.strip() for s in segments)
        except Exception as e:
            print("erreur", type(e).__name__, flush=True)
            return self.repondre(500, {"erreur": "son illisible"})
        self.repondre(200, {"texte": texte, "duree": round(info.duration, 1), "calcul": round(time.monotonic() - t, 1)})

    def log_message(self, *a):
        pass                # ne garde aucune trace de ce qui est dit


print(f"prêt sur le port {PORT}", flush=True)
http.server.ThreadingHTTPServer(("", PORT), Page).serve_forever()
