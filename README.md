# Mitel_Control

Un utilitaire vibecodé pour gérer les téléphones Mitel SIP sans écrire a la main

Application web (Flask) : éditeur de fichiers `.cfg` par modèle, synchronisation SFTP, inventaire des postes, reboot à distance et conversion de fonds d'écran.

## Lancer en local

```bash
pip install -r requirements.txt
python app.py
```

Puis ouvrir http://127.0.0.1:8000. Sans `APP_PASSWORD`, aucune authentification n'est demandée.

## Hébergement Docker

```bash
cp .env.example .env   # définir APP_PASSWORD et SECRET_KEY
docker compose up -d --build
```

Ouvrir `http://<serveur>:8067` et se connecter avec `APP_PASSWORD`.

- Les données (inventaire `endpoints.json`, modèles `phone_models/`) sont persistées dans le volume `mitel-data` (`/data`).
- Le serveur doit pouvoir joindre les téléphones et le serveur SFTP/TFTP.
- Le conteneur tourne en `network_mode: host`, nécessaire à « Auto-Fetch MAC » (ARP), sur un hôte Linux.
  L'application écoute directement sur le port `PORT` de l'hôte (8067 par défaut, modifiable dans `.env`).
  Sans mode hôte, voir le commentaire dans `docker-compose.yml`.
- Pour une exposition sur Internet, placer un reverse proxy HTTPS (Caddy, Traefik, nginx) devant le port 8067 et passer `SESSION_COOKIE_SECURE=1`.
- Les identifiants SFTP et le mot de passe web des téléphones ne sont jamais stockés côté serveur : ils sont envoyés à chaque action.

## Redémarrage des postes

Le bouton « Reboot » essaie successivement :

1. le signal SIP `check-sync`, envoyé par le FreePBX au poste enregistré à cette adresse. Le téléphone relit ses fichiers et ne redémarre que s'ils ont changé. Aucun mot de passe de téléphone n'est nécessaire. Le module passe par Asterisk ; la version Docker se connecte en SSH avec les identifiants SFTP, dont l'utilisateur doit pouvoir lancer `asterisk -rx` ;
2. la page *Reset* de l'interface web du téléphone (`/reset.html`, identifiant `admin` + « Phone web password ») ;
3. la commande XML `Command: Reset` : le téléphone ne l'exécute que si l'IP du serveur figure dans `xml application post list` (onglet Global → *XML & action URIs*).

Les deux dernières méthodes sont tentées en HTTP puis en HTTPS, et le redémarrage n'est annoncé que si le poste passe réellement hors ligne. En cas d'échec, le message indique ce que chaque tentative a renvoyé.

## Module FreePBX 17

`freepbx/mitelconfig` est une version native (PHP) de l'application, intégrée à FreePBX (menu Connectivity). Elle n'utilise
ni Docker ni SFTP : les fichiers de `/tftpboot` sont lus et écrits directement, l'adresse du PBX est détectée, et une ligne
peut être remplie depuis une extension.

Première installation, en root sur le FreePBX :

```bash
git clone https://github.com/fauwzk/Mitel_Control.git /root/Mitel_Control
/root/Mitel_Control/update.sh
```

- `update.sh` signe le module localement (`freepbx/sign.sh`), pour ce serveur seulement : FreePBX ne le signale plus comme
  non signé, mais prévient toujours si ses fichiers sont modifiés.
- L'annuaire `directory.csv` réunit les extensions et les contacts externes partagés de Contact Manager. Il est refait à
  chaque « Apply Config » et vérifié toutes les 10 minutes ; les téléphones le relisent au démarrage. Le préfixe de sortie
  des contacts externes est le réglage `directory_prefix` du module (vide par défaut).
- Une touche de type `xml` peut afficher ce même annuaire en direct, sans redémarrer le téléphone, avec la valeur
  `http://<IP du FreePBX>/admin/ajax.php?module=mitelconfig&command=phonebook`. Pour le
  « Remote Phone Book » d'un Yealink, ajouter `&format=yealink` à cette adresse. Cette page n'est servie qu'au réseau local.
- Avant chaque remplacement, l'ancien `.cfg` est conservé en `.cfg.bak`.
- Désinstallation : `fwconsole ma uninstall mitelconfig` (supprime aussi l'inventaire du module).

## Mise à jour

La même commande sert sur l'hôte Docker et sur le FreePBX, depuis le dossier du dépôt :

```bash
./update.sh
```

Elle récupère la dernière version, puis reconstruit le conteneur ou installe le module selon la machine. Sur le FreePBX,
rien n'est installé si `tests/compat.php` détecte une différence avec la version Docker.

## Téléphonie (FETS)

[docs/telephonie.md](docs/telephonie.md) décrit l'installation complète. Les services associés ont chacun leur dossier :

- `airplay/` : récepteur AirPlay écouté depuis les téléphones (`*884`) ;
- `reconnaissance/` : commandes vocales (`*885`) ;
- `horloge/` : horloge parlante (`*60`) ;
- `repondeur/` : annonce des appels de la ligne fixe sur Discord ;
- `supervision/` : Zabbix et relevé d'état d'Asterisk.

## Développement

Les deux versions partagent les schémas (`phone_schemas.py`) et l'interface (`static/app.js`). Après les avoir modifiés :

```bash
python freepbx/build.py    # recopie schémas et interface dans le module
python tests/compat.py     # même jeu de tests que tests/compat.php
```

Une règle de lecture ou d'écriture des `.cfg` se modifie dans `mitel_core.py` et dans `freepbx/mitelconfig/lib/MitelCore.php`,
avec un cas dans `tests/compat.json`. Augmenter la version dans `freepbx/mitelconfig/module.xml`.
