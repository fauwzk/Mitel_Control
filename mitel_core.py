import base64
import http.client
import io
import ipaddress
import json
import os
import platform
import posixpath
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.parse
from contextlib import contextmanager

import paramiko
from PIL import Image, ImageOps

from phone_schemas import SCHEMA_VERSION, TIME_ZONE_NAMES, builtin_schemas

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
MODEL_DIR = os.path.join(DATA_DIR, "phone_models")
ENDPOINT_FILE = os.path.join(DATA_DIR, "endpoints.json")
WALLPAPER_NAME = "fond_leger.png"

_endpoints_lock = threading.Lock()


class OpError(Exception):
    """Erreur métier dont le message peut être affiché tel quel à l'utilisateur."""


# --- Schémas de modèles ------------------------------------------------------

def initialize_comprehensive_models(force=False):
    """Écrit les schémas intégrés dans MODEL_DIR.

    Un fichier existant est conservé, sauf s'il date d'une version de schéma plus ancienne
    (il est alors sauvegardé en .bak puis remplacé) ou si force=True.
    """
    os.makedirs(MODEL_DIR, exist_ok=True)
    for name, data in builtin_schemas().items():
        filepath = os.path.join(MODEL_DIR, f"{name}.json")
        if os.path.exists(filepath) and not force:
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    current = json.load(f).get("version", 1)
            except Exception:
                current = 0
            if current >= SCHEMA_VERSION:
                continue
            shutil.copy(filepath, filepath + ".bak")
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)


def initialize_data():
    os.makedirs(DATA_DIR, exist_ok=True)
    seed = os.path.join(BASE_DIR, "endpoints.json")
    if not os.path.exists(ENDPOINT_FILE) and os.path.exists(seed):
        shutil.copy(seed, ENDPOINT_FILE)
    initialize_comprehensive_models()


def list_models():
    if not os.path.isdir(MODEL_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(MODEL_DIR) if f.endswith(".json") and f != "generic.json")


def load_schema(name):
    if name != "generic" and name not in list_models():
        raise OpError(f"Unknown model: {name}")
    with open(os.path.join(MODEL_DIR, f"{name}.json"), "r", encoding="utf-8") as f:
        return json.load(f)


# --- Fichiers .cfg -----------------------------------------------------------

# --- Fuseau horaire ------------------------------------------------------------
# Les Mitel attendent un code de leur annexe A (« FR-Paris »). Le firmware 6.x ignore les
# chaînes POSIX (« CET-1CEST,M3.5.0,M10.5.0 ») et reste en UTC : on les convertit au chargement.

POSIX_TZ_TO_MITEL = {
    "CET-1CEST": "FR-Paris", "MET-1MEST": "FR-Paris", "CET-1": "FR-Paris",
    "WET0WEST": "PT-Lisbon", "GMT0BST": "GB-London", "IST-1GMT0": "IE-Dublin",
    "EET-2EEST": "GR-Athens", "MSK-3": "RU-Moscow",
    "EST5EDT": "US-Eastern", "CST6CDT": "US-Central", "MST7MDT": "US-Mountain",
    "PST8PDT": "US-Pacific", "AKST9AKDT": "US-Alaska", "HST10": "US-Hawaii",
    "AST4": "MQ-Martinique", "AST4ADT": "CA-Atlantic", "NST3:30NDT": "CA-Newfoundland",
    "<-03>3": "GF-Cayenne", "<+04>-4": "MU-Mauritius",
}


def normalize_time_zone(value):
    """Renvoie le code Mitel correspondant à value, ou None si aucune conversion n'est connue."""
    v = (value or "").strip().strip('"')
    if not v:
        return None
    by_lower = {n.lower(): n for n in TIME_ZONE_NAMES}
    if v.lower() in by_lower:
        return by_lower[v.lower()]
    # POSIX : la partie avant la première virgule identifie le fuseau
    posix = v.split(",", 1)[0].replace(" ", "")
    if posix in POSIX_TZ_TO_MITEL:
        return POSIX_TZ_TO_MITEL[posix]
    # IANA (« Europe/Paris ») : on cherche la ville dans les codes Mitel
    if "/" in v:
        city = v.rsplit("/", 1)[1].replace("_", " ").lower()
        for name in TIME_ZONE_NAMES:
            if name.split("-", 1)[-1].lower() == city:
                return name
    return None


def check_time_zone(data):
    """Convertit « time zone name » en code Mitel si possible ; renvoie les avertissements."""
    value = data.get("time zone name")
    if not value:
        return []
    code = normalize_time_zone(value)
    if code == value:
        return []
    if code:
        data["time zone name"] = code
        return [f'time zone name "{value}" is not a Mitel code (ignored by firmware 6.x): converted to {code}.']
    return [f'time zone name "{value}" is not a Mitel code: firmware 6.x will ignore it and stay on UTC. '
            "Pick a value from the Time zone list."]


def generate_cfg_string(values, raw_text, server_ip):
    vals = {}
    prepends = {}
    for key, val in values.items():
        if "prepend" in key:
            prepends[key.replace("prepend", "value")] = val
        else:
            vals[key] = val

    lines = ["# Provisioning Profile"]

    # 1. Variables standards issues du formulaire (dans l'ordre du schéma)
    for key in vals:
        val = vals[key]
        if val == "":
            continue
        if key in prepends and prepends[key] != "":
            lines.append(f"{key}: {prepends[key]}{val}")
        elif key in ["background image", "screen saver background image"]:
            if not val.startswith(("http://", "https://", "tftp://")):
                lines.append(f"{key}: http://{server_ip}/{val}")
            else:
                lines.append(f"{key}: {val}")
        elif key == "directory 1":
            if not val.startswith(("http://", "https://", "tftp://")):
                lines.append(f"{key}: tftp://{server_ip}/{val}")
            else:
                lines.append(f"{key}: {val}")
        else:
            lines.append(f"{key}: {val}")

    # 2. Variables personnalisées de l'éditeur brut (lignes marquées [CUSTOM])
    custom_lines_found = False
    for rline in (raw_text or "").split("\n"):
        rline = rline.strip()
        if rline.startswith("[CUSTOM]"):
            if not custom_lines_found:
                lines.append("\n# Custom / Unmapped Settings")
                custom_lines_found = True
            clean_line = rline.replace("[CUSTOM]", "", 1).strip()
            if clean_line:
                lines.append(clean_line)

    return "\n".join(lines) + "\n"


def _strip_comment(val):
    # Un "#" hors guillemets commence un commentaire (un "#" entre guillemets est un dièse)
    in_quotes = False
    for i, c in enumerate(val):
        if c == '"':
            in_quotes = not in_quotes
        elif c == "#" and not in_quotes:
            return val[:i].strip()
    return val.strip()


def _model_from_inventory(filename):
    mac = re.sub(r"[^0-9A-F]", "", (filename or "").upper())[:12]
    if len(mac) != 12:
        return None
    for ep in load_endpoints():
        if re.sub(r"[^0-9A-F]", "", ep.get("mac", "").upper()) == mac:
            label = ep.get("label", "").lower()
            for model in list_models():
                if model.lower().rstrip("i") in label:
                    return model
    return None


def parse_cfg_text(text, filename=None):
    parsed_data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            parsed_data[key.strip()] = _strip_comment(val)

    # Le modèle déclaré dans l'inventaire (libellé du poste) prime sur la détection par clés
    detected_model = _model_from_inventory(filename)
    if not detected_model:
        keys = list(parsed_data)
        if any(k.startswith("hardkey") for k in keys):
            detected_model = "6920"
        elif any(k.startswith("prgkey") for k in keys):
            detected_model = "6863i"
        elif any(k.startswith(("softkey", "topsoftkey", "expmod")) for k in keys):
            detected_model = "6867i"
    if detected_model not in list_models():
        detected_model = None

    return parsed_data, detected_model, check_time_zone(parsed_data)


def safe_filename(name):
    clean = posixpath.basename((name or "").replace("\\", "/")).strip()
    if not clean or clean in (".", ".."):
        raise OpError("Invalid filename.")
    return clean


# --- SFTP --------------------------------------------------------------------

@contextmanager
def ssh_transport(creds):
    host = (creds.get("host") or "").strip()
    if not host:
        raise OpError("SFTP host is required.")
    sock = socket.create_connection((host, 22), timeout=10)
    transport = paramiko.Transport(sock)
    try:
        transport.connect(username=creds.get("user", ""), password=creds.get("password", ""))
        yield transport
    finally:
        transport.close()


@contextmanager
def sftp_session(creds):
    with ssh_transport(creds) as transport:
        sftp = paramiko.SFTPClient.from_transport(transport)
        try:
            yield sftp
        finally:
            sftp.close()


def sftp_list(creds, path):
    with sftp_session(creds) as sftp:
        files = sftp.listdir(path)
    return sorted(f for f in files if f.endswith(".cfg") or f.endswith(".txt"))


def sftp_read(creds, path, name):
    buf = io.BytesIO()
    with sftp_session(creds) as sftp:
        sftp.getfo(posixpath.join(path, safe_filename(name)), buf)
    return buf.getvalue().decode("utf-8", errors="replace")


def sftp_write(creds, path, name, content):
    with sftp_session(creds) as sftp:
        sftp.putfo(io.BytesIO(content.encode("utf-8")), posixpath.join(path, safe_filename(name)))


def process_and_upload_wallpaper(creds, path, stream):
    buf = io.BytesIO()
    try:
        with Image.open(stream) as img:
            img_fitted = ImageOps.fit(img, (320, 240), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            img_fitted.quantize(colors=256).save(buf, format="PNG")
    except Exception as e:
        raise OpError(f"Image Pipeline Error: {e}")
    buf.seek(0)
    with sftp_session(creds) as sftp:
        sftp.putfo(buf, posixpath.join(path, WALLPAPER_NAME))
    return WALLPAPER_NAME


# --- Téléphones --------------------------------------------------------------

def _validate_ip(ip):
    try:
        return str(ipaddress.ip_address((ip or "").strip()))
    except ValueError:
        raise OpError(f"Invalid IP address: {ip!r}")


def fetch_mac_from_ip(ip):
    ip = _validate_ip(ip)
    windows = platform.system().lower() == "windows"
    ping_cmd = ["ping", "-n", "1", ip] if windows else ["ping", "-c", "1", "-W", "1", ip]
    subprocess.run(ping_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)

    arp_cmd = ["arp", "-a", ip] if windows else ["arp", "-n", ip]
    try:
        output = subprocess.check_output(arp_cmd, universal_newlines=True, timeout=5)
    except Exception as e:
        raise OpError(f"ARP Lookup failed: {e}")

    mac_match = re.search(r"([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})", output)
    if not mac_match:
        raise OpError(f"Phone at {ip} did not respond or isn't on the local subnet.")
    return mac_match.group(0).replace("-", ":").upper()


REBOOT_XML = '<AastraIPPhoneExecute><ExecuteItem URI="Command: Reset"/></AastraIPPhoneExecute>'
REBOOT_CONFIRM_SECONDS = 15
NOTIFY_CONFIRM_SECONDS = 30     # le téléphone relit d'abord ses fichiers


class _PhoneDropped(Exception):
    """Le téléphone a coupé la connexion après réception de la requête (il redémarre)."""


def _phone_post(ip, scheme, path, fields, pwd):
    """POST sans suivre les redirections ; renvoie (statut, en-tête Location, IP source vue localement)."""
    if scheme == "https":
        # Les téléphones utilisent un certificat auto-signé
        conn = http.client.HTTPSConnection(ip, timeout=5, context=ssl._create_unverified_context())
    else:
        conn = http.client.HTTPConnection(ip, timeout=5)
    token = base64.b64encode(f"admin:{pwd}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/x-www-form-urlencoded"}
    try:
        conn.connect()
        local_ip = conn.sock.getsockname()[0]
        conn.request("POST", path, body=urllib.parse.urlencode(fields), headers=headers)
        try:
            resp = conn.getresponse()
            resp.read(4096)
        except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError, socket.timeout):
            raise _PhoneDropped()
        return resp.status, resp.getheader("Location", ""), local_ip
    finally:
        conn.close()


def _phone_reachable(ip):
    for port in (80, 443):
        try:
            with socket.create_connection((ip, port), timeout=1):
                return True
        except OSError:
            continue
    return False


def _wait_offline(ip, seconds=REBOOT_CONFIRM_SECONDS):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not _phone_reachable(ip):
            return True
        time.sleep(1)
    return False


def asterisk_endpoint(contacts, ip):
    """Poste enregistré à cette adresse, d'après « pjsip show contacts »."""
    m = re.search(rf"^\s*Contact:\s+([\w.-]+)/sips?:(?:[^@\s]*@)?{re.escape(ip)}[:;\s]", contacts, re.MULTILINE)
    return m.group(1) if m else None


def notify_phone(creds, ip):
    """Demande au FreePBX d'envoyer au téléphone le NOTIFY « check-sync ». Renvoie le poste prévenu."""
    def asterisk(transport, command):
        channel = transport.open_session(timeout=10)
        try:
            channel.settimeout(10)
            channel.exec_command(f"asterisk -rx '{command}'")
            output = channel.makefile("r").read().decode("utf-8", errors="replace")
            if channel.recv_exit_status() != 0:
                raise OpError("this SSH user cannot run Asterisk commands")
            return output
        finally:
            channel.close()

    with ssh_transport(creds) as transport:
        endpoint = asterisk_endpoint(asterisk(transport, "pjsip show contacts"), ip)
        if not endpoint:
            raise OpError("no extension is registered from this address")
        output = asterisk(transport, f"pjsip send notify aastra-check-cfg endpoint {endpoint}")
        if "Sending NOTIFY" not in output:
            raise OpError(output.strip() or "refused by Asterisk")
    return endpoint


def reboot_phone(ip, pwd, creds=None):
    """Redémarre un poste et vérifie qu'il passe réellement hors ligne.

    1. NOTIFY « check-sync » envoyé par le FreePBX, si la connexion SFTP est renseignée : le téléphone
       relit ses fichiers, sans mot de passe web, et ne redémarre que s'ils ont changé.
    2. Page « Reset » de l'interface web (authentification admin, reset.html / resetOption=0).
    3. Push XML « Command: Reset » : le téléphone ne l'exécute que si l'IP émettrice figure dans
       « xml application post list ».
    Les méthodes 2 et 3 sont tentées en HTTP puis en HTTPS (interface web passée en HTTPS seul).
    """
    ip = _validate_ip(ip)
    if not _phone_reachable(ip):
        raise OpError(f"{ip} is unreachable from the server (ports 80/443). Check the IP and the network route.")

    methods = [
        ("web UI reset", "/reset.html", {"resetOption": "0"}),
        ("XML push", "/", {"xml": REBOOT_XML}),
    ]
    attempts = []
    local_ip = None
    unchanged = None
    if creds and creds.get("host") and creds.get("password"):
        try:
            endpoint = notify_phone(creds, ip)
            if _wait_offline(ip, NOTIFY_CONFIRM_SECONDS):
                return f"{ip} is restarting (confirmed, extension {endpoint} notified by the PBX)."
            # Le téléphone a relu ses fichiers : il ne redémarre que s'ils ont changé
            unchanged = (f"{ip} was told by the PBX to reload its files, but it did not restart: nothing new to apply, "
                         "or it is in a call. To force a restart, enter the phone's web password.")
            if not pwd:
                return unchanged
            attempts.append(f"PBX notify: sent to extension {endpoint} but the phone stayed online")
        except (OpError, OSError, EOFError, paramiko.SSHException) as e:
            attempts.append(f"PBX notify: {e or type(e).__name__}")
    for name, path, fields in methods:
        for scheme in ("http", "https"):
            try:
                status, location, local_ip = _phone_post(ip, scheme, path, fields, pwd)
            except _PhoneDropped:
                status, location = "dropped", ""
            except OSError as e:
                attempts.append(f"{name} {scheme}: {e}")
                continue

            if status == 401:
                if unchanged:
                    return f"{unchanged} The one given was rejected."
                raise OpError(" ".join([f"{ip} rejected the admin password (HTTP 401). Check the Phone Web Password."]
                                       + [f"{a}." for a in attempts]))
            if status in (301, 302, 303, 307, 308):
                attempts.append(f"{name} {scheme}: redirected to {location or '?'}")
                continue
            if status != "dropped" and status >= 400:
                attempts.append(f"{name} {scheme}: HTTP {status}")
                break
            if _wait_offline(ip):
                return f"{ip} is restarting (confirmed, via {name} over {scheme.upper()})."
            attempts.append(f"{name} {scheme}: accepted (HTTP {status}) but the phone stayed online")
            break

    hint = (f" For the XML method, the server's IP must be in the phone's \"xml application post list\""
            f" (seen locally as {local_ip}; behind Docker NAT, use the Docker host's IP)." if local_ip else "")
    raise OpError(f"{ip} did not restart. " + "; ".join(attempts) + "." + hint)


# --- Inventaire --------------------------------------------------------------

def load_endpoints():
    if not os.path.exists(ENDPOINT_FILE):
        return []
    try:
        with open(ENDPOINT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_endpoints(endpoints):
    with open(ENDPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump(endpoints, f, indent=4)


def _endpoint_fields(mac, ip, label):
    mac = (mac or "").upper().strip()
    if not mac:
        raise OpError("MAC address is required!")
    ip = (ip or "").strip()
    if ip:
        ip = _validate_ip(ip)
    return {"mac": mac, "ip": ip, "label": (label or "").strip()}


def add_endpoint(mac, ip, label):
    entry = _endpoint_fields(mac, ip, label)
    with _endpoints_lock:
        endpoints = load_endpoints()
        if any(e["mac"] == entry["mac"] for e in endpoints):
            raise OpError(f"{entry['mac']} is already in the inventory: select it and use Update Selected.")
        endpoints.append(entry)
        _save_endpoints(endpoints)
    return endpoints


def update_endpoint(old_mac, mac, ip, label):
    entry = _endpoint_fields(mac, ip, label)
    with _endpoints_lock:
        endpoints = load_endpoints()
        index = next((i for i, e in enumerate(endpoints) if e["mac"] == old_mac), None)
        if index is None:
            raise OpError(f"{old_mac} is no longer in the inventory.")
        if entry["mac"] != old_mac and any(e["mac"] == entry["mac"] for e in endpoints):
            raise OpError(f"{entry['mac']} is already in the inventory.")
        endpoints[index] = entry
        _save_endpoints(endpoints)
    return endpoints


def delete_endpoint(mac):
    with _endpoints_lock:
        endpoints = [e for e in load_endpoints() if e["mac"] != mac]
        _save_endpoints(endpoints)
    return endpoints
