#!/usr/bin/python3 -I
"""État de FreeSWITCH en JSON pour Zabbix : appels en cours, postes et liaisons. Lecture seule."""
import json
import re
import subprocess
import xml.etree.ElementTree as ET


def run(*command, **env):
    return subprocess.run(command, capture_output=True, text=True, timeout=5, env={"PATH": "/usr/bin:/bin", **env}).stdout


def cli(command):
    return run("/usr/bin/fs_cli", "-x", command)


count = re.search(r"(\d+) total", cli("show calls count"))
lines = []
if count:
    config = dict(re.findall(r"^database\.0\.(\w+) *= *(.*?) *$", open("/etc/fusionpbx/config.conf").read(), re.M))

    def query(sql):
        return json.loads(run("/usr/bin/psql", "-h", config["host"], "-p", config["port"], "-U", config["username"], "-d", config["name"],
                              "-XAtc", f"select coalesce(json_agg(x), '[]') from ({sql}) x", PGPASSWORD=config["password"]) or "[]")

    online = {row["reg_user"] for row in json.loads(cli("show registrations as json")).get("rows", [])}
    for row in query("select extension, coalesce(nullif(effective_caller_id_name, ''), description, '') as nom"
                     " from v_extensions where enabled::text in ('true', 't') order by extension"):
        lines.append({"id": row["extension"], "nom": f"{row['extension']} {row['nom']}".strip(), "en_ligne": int(row["extension"] in online)})
    # Liaisons : UP = l'autre côté répond aux contrôles, même sans enregistrement
    up = {g.findtext("name", "").lower() for g in ET.fromstring(cli("sofia xmlstatus gateway").split("?>", 1)[-1]).iter("gateway")
          if g.findtext("status") == "UP"}
    for row in query("select gateway_uuid::text as id, gateway as nom from v_gateways where enabled::text in ('true', 't') order by gateway"):
        lines.append({"id": row["id"], "nom": f"Liaison {row['nom']}", "en_ligne": int(row["id"].lower() in up)})
print(json.dumps({"appels": int(count[1]) if count else None, "lignes": lines}, ensure_ascii=False))
