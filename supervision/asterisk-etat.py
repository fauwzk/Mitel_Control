#!/usr/bin/python3 -I
"""État d'Asterisk en JSON pour Zabbix : appels en cours, extensions et lignes. Lecture seule."""
import json
import re
import subprocess


def cli(command):
    return subprocess.run(["/usr/sbin/asterisk", "-rx", command], capture_output=True, text=True, timeout=5).stdout


names = dict(re.findall(r"^/AMPUSER/(\d+)/cidname\s*: (.*?)\s*$", cli("database show AMPUSER"), re.M))
online = {}
for name, status, rtt in re.findall(r"^\s*Contact:\s+([^/\s<]+)/\S+\s+\S+\s+(\S+)\s+(\S+)", cli("pjsip show contacts"), re.M):
    # NonQual : enregistré, mais sans surveillance (Qualify Frequency à 0)
    if status in ("Avail", "NonQual"):
        online[name] = 0 if rtt == "nan" else float(rtt)
lines = []
for name in re.findall(r"^\s*Endpoint:\s+([^/\s<]+)", cli("pjsip show endpoints"), re.M):
    if name != "anonymous":
        label = f"{name} {names[name]}" if name in names else name
        lines.append({"id": name, "nom": label, "en_ligne": int(name in online), "ms": online.get(name, 0)})
count = cli("core show channels count")
calls = re.search(r"(\d+) active call", count)
print(json.dumps({"appels": int(calls[1]) if calls else None, "lignes": lines}, ensure_ascii=False))
