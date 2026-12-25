#!/usr/bin/python3 -I
"""État de la ligne fixe en JSON pour Zabbix : appel en cours, appels du jour, messages, mode nuit. Lecture seule, sans numéro."""
import datetime, glob, json, os, re, subprocess

VOIE = "PJSIP/SPA8800_FXO1"


def lancer(*commande, **env):
    return subprocess.run(commande, capture_output=True, text=True, timeout=8, env={**os.environ, **env}).stdout


with open("/etc/freepbx.conf") as f:
    acces = dict(re.findall(r"""\$amp_conf\[['"](\w+)['"]\]\s*=\s*['"](.*?)['"];""", f.read()))

etat, duree = 0, 0
for ligne in lancer("/usr/sbin/asterisk", "-rx", "core show channels concise").splitlines():
    c = ligne.split("!")
    if c[0].startswith(VOIE) and len(c) > 11:
        etat, duree = (2 if c[5] == "AppDial" else 1), int(c[11] or 0)

# Une communication compte une fois, même si elle fait sonner plusieurs postes
sql = f"""select ifnull(sum(e),0), ifnull(sum(e*d),0), ifnull(sum(1-e),0), ifnull(sum((1-e)*d),0) from
 (select max(channel like '{VOIE}%') e, max(billsec) d from asteriskcdrdb.cdr
  where calldate >= curdate() and (channel like '{VOIE}%' or dstchannel like '{VOIE}%') group by linkedid) t;
 select unix_timestamp(max(calldate)) from asteriskcdrdb.cdr where calldate > now() - interval 60 day and channel like '{VOIE}%'"""
r = lancer("mysql", "-h", acces.get("AMPDBHOST", "localhost"), "-u", acces["AMPDBUSER"], "-N", "-e", sql, MYSQL_PWD=acces["AMPDBPASS"]).split()
recus, duree_recus, emis, duree_emis = (int(float(x)) for x in r[:4])

force = lancer("/usr/sbin/asterisk", "-rx", "database get TC 1")
heure = datetime.datetime.now().hour
nuit = 0 if "false_sticky" in force else 2 if heure >= 23 or heure < 7 else 1
try:  # preuve de passage de Zabbix, pour guetteur-zabbix
    open("/run/guetteur-zabbix/passage", "w").close()
except OSError:
    pass
print(json.dumps({
    "etat": etat, "duree": duree, "recus": recus, "duree_recus": duree_recus, "emis": emis, "duree_emis": duree_emis,
    "dernier": int(r[4]) if len(r) > 4 and r[4].isdigit() else 0, "nuit": nuit,
    "messages": len(glob.glob("/var/spool/asterisk/voicemail/default/19/INBOX/msg*.txt"))}))
