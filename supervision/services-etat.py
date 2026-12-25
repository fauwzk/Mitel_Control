#!/usr/bin/python3 -I
"""État des services Docker de fets-host en JSON pour Zabbix. Lecture seule."""
import json, subprocess

SERVICES = {"mitel-control": "Mitel Control", "airplay-recepteur-1": "AirPlay", "airplay-relais-1": "AirPlay relais",
            "reconnaissance-reconnaissance-1": "Voix", "supervision-server-1": "Zabbix",
            "supervision-web-1": "Zabbix web", "supervision-db-1": "Zabbix base"}
r = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.State}}|{{.Status}}"], capture_output=True, text=True, timeout=10, check=True)
vus = {n: int(e == "running" and "unhealthy" not in s) for n, e, s in (l.split("|") for l in r.stdout.splitlines())}
print(json.dumps({"services": [{"id": i, "nom": nom, "etat": vus.get(i, 0)} for i, nom in SERVICES.items()]}, ensure_ascii=False))
