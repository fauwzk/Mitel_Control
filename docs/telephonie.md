# FETS : documentation technique

Fauwzk Engineering Telephony Services, au 25 décembre 2026. Adresses et noms propres à mon réseau.

1. [Architecture](#1-architecture)
2. [Machines et versions](#2-machines-et-versions)
3. [Réseau](#3-réseau)
4. [Téléphones et passerelle](#4-téléphones-et-passerelle)
5. [Plan de numérotation](#5-plan-de-numérotation)
6. [Ligne fixe](#6-ligne-fixe)
7. [FusionPBX](#7-fusionpbx)
8. [Serveur modem](#8-serveur-modem)
9. [Musique et radios](#9-musique-et-radios)
10. [Annuaire et photos](#10-annuaire-et-photos)
11. [Reconnaissance vocale](#11-reconnaissance-vocale)
12. [Supervision](#12-supervision)
13. [Sauvegardes](#13-sauvegardes)
14. [Exploitation](#14-exploitation)
15. [Dépannage](#15-dépannage)
16. [Fichiers et services](#16-fichiers-et-services)

## 1. Architecture

Un FreePBX 17 (Asterisk 22, PJSIP) relie les téléphones, la ligne fixe Orange, Discord et un second standard FusionPBX. Tout tourne sur un seul Proxmox, `neptune`.

```mermaid
flowchart LR
    PSTN[Ligne fixe Orange] --- SPA[SPA8800<br>10.19.13.2]
    DIS[Discord<br>sipcord.net] --- PBX
    SPA --- PBX[FreePBX<br>10.19.13.1]
    TEL[Mitel, Sangoma, DECT] --- PBX
    PBX --- FUS[FusionPBX<br>10.19.13.20]
    PBX --- MOD[fets-modem<br>10.19.13.253]
    PBX --- HOST[fets-host<br>10.19.13.254]
    HOST -.surveille.-> PBX
```

| Composant | Rôle |
| --- | --- |
| FreePBX | SIP, menus vocaux, messagerie, annuaire, TFTP des Mitel |
| FusionPBX | Standard d’essai (FreeSWITCH), postes 30x |
| fets-modem | Répond aux modems en SIP, donne Internet en PPP |
| fets-host | Zabbix, AirPlay, reconnaissance vocale, Mitel Control |
| SPA8800 | Passerelle : 1 ligne fixe (FXO) et 4 prises analogiques (FXS) |

## 2. Machines et versions

### Machines virtuelles

| VMID | Nom | Type | Adresse |
| --- | --- | --- | --- |
| 101 | fets-freepbx | LXC | 10.19.13.1 |
| 113 | fets-host | VM | 10.19.13.254 |
| 115 | fets-fusionpbx | LXC | 10.19.13.20 |
| 116 | fets-modem | LXC | 10.19.13.253 |
| 117 | fets-pc-modem | VM | 10.19.13.252 |

| VMID | Cœurs | Mémoire | Disque | Démarrage auto |
| --- | --- | --- | --- | --- |
| 101 | 4 | 6 Go | 32 Go | Oui |
| 113 | 6 | 4 Go | 11 Go | Oui |
| 115 | 2 | 2 Go | 16 Go | Oui |
| 116 | 2 | 512 Mo | 4 Go | Oui |
| 117 | 2 | 2 Go | 16 Go | Non |

- **VM 113 :** processeur de type `host`. AVX2 est nécessaire à la reconnaissance vocale.
- **LXC 116 :** `/dev/ppp` est passé au conteneur (`dev0: /dev/ppp`).
- **VM 117 :** écran SPICE (`vga: qxl`).

### Logiciels

| Machine | Logiciel | Version |
| --- | --- | --- |
| neptune | Proxmox VE | 9.3.1 |
| fets-freepbx | Debian | 12 |
| fets-freepbx | FreePBX (framework) | 17.0.35 |
| fets-freepbx | Asterisk | 22.12.0 |
| fets-freepbx | PHP | 8.2.37 |
| fets-freepbx | Module Mitel Control | 17.0.5 |
| fets-fusionpbx | FusionPBX | 5.6 |
| fets-fusionpbx | FreeSWITCH | 1.11.5 |
| fets-host | Debian | 12 |
| fets-host | Docker | 29.10.2 |
| fets-host | Zabbix | 7.0.33 |
| fets-host | PostgreSQL | 16.16 |
| fets-host | shairport-sync | 4.3.7 |
| fets-host | faster-whisper | 1.2.1 |
| fets-modem | Debian | 13 |
| fets-modem | D-Modem | 1.0.0 |
| fets-modem | pppd | 2.5.2 |

## 3. Réseau

Un seul réseau, `10.19.0.0/16`, passerelle `10.19.0.1`. Les équipements Fets sont en `10.19.13.x`.

### Ports du FreePBX

| Port | Protocole | Usage |
| --- | --- | --- |
| 5060 | UDP | SIP (PJSIP) |
| 10000 à 20000 | UDP | RTP |
| 69 | UDP | TFTP, réglages des Mitel |
| 80 | TCP | Interface web, annuaire, photos |
| 84 | TCP | HTTP, réglages du Sangoma |
| 10050 | TCP | Agent Zabbix |

### Ports des autres machines

| Machine | Port | Usage |
| --- | --- | --- |
| SPA8800 | 5060 | Prise FXS 1 |
| SPA8800 | 5061 | Ligne fixe (Line 1) |
| SPA8800 | 5160 | Prise FXS 2 |
| FusionPBX | 5060, 5080 | SIP, profils interne et externe |
| fets-modem | 5060, 5062, 5064 | Numéros 1001, 1002, 1003 |
| fets-modem | 8888, 53 | Proxy et DNS du 1002 |
| fets-host | 8067 | Mitel Control |
| fets-host | 8068 | Zabbix |
| fets-host | 5000, 8069 | AirPlay, relais vers le FreePBX |
| fets-host | 8071 | Reconnaissance vocale |

Les ports 8069 et 8071 n’acceptent que le FreePBX. Les agents Zabbix (10050) écoutent sur chaque serveur surveillé.

### Son

| Postes | Codecs, par préférence |
| --- | --- |
| 15, 16, 17 (Mitel) | slin16, G.722, A-law, µ-law |
| 11 à 14 | Opus, G.722, A-law, µ-law |
| Ligne fixe | A-law, µ-law |
| FusionPBX | G.722, A-law, µ-law |
| 1001 à 1003 (modems) | A-law seul |

- **DTMF :** RFC 4733. Paquets de 20 ms.
- **QoS :** la signalisation est marquée CS3.
- **Mitel :** le `slin16` correspond à la charge utile 113 dans `sip customized codec`.

## 4. Téléphones et passerelle

| Appareil | Adresse | Poste | Version |
| --- | --- | --- | --- |
| Mitel 6867i | 10.19.13.10 | 16 | 5.0.0.2039 |
| Mitel 6863i | 10.19.13.11 | 15 | 5.1.0.2051 |
| Yealink W70B | 10.19.13.12 | 14 | 146.85.65.4 |
| Sangoma S705 | 10.19.13.13 | 13 | 3.0.4.88 |
| Mitel 6920 | 10.19.13.14 | 17 | 6.6.0.83 |
| Cisco SPA8800 | 10.19.13.2 | – | 6.1.11 |
| HP 2520-8-PoE | 10.19.13.3 | – | – |
| A5000 (éteint) | 10.19.13.5 | – | – |

### Approvisionnement

| Appareil | Fichier dans `/tftpboot` | Relecture |
| --- | --- | --- |
| Mitel | `<MAC>.cfg` | Chaque nuit vers 4 h |
| Yealink | `<mac>.cfg` | Toutes les 60 min |
| Sangoma | `cfg<mac>.xml` | Au démarrage |

- **Mitel :** `auto resync mode: 1`. Le NOTIFY SIP `aastra-check-cfg` force une relecture ; le poste redémarre seulement si son fichier a changé.
- **Yealink :** le modèle est `yealink/w70b.cfg` dans ce dépôt.
- **Sangoma :** l’End Point Manager réécrit le fichier. Il faut alors remettre `P23280` (adresse des photos).

### Touches

| Poste | Touches programmées |
| --- | --- |
| 6920, 6867i | Discord, Fixe, voyants des postes, DND, Météo, PC |
| 6920, 6867i | Parquer, places 71 et 72, Interphone, radios |
| 6920, 6867i | Nuit, Annonce, AirPlay, Annuaire |
| 6867i | Messages, Journal et Bis en bas de l’écran |
| 6863i | Voyants des postes 17 et 14, DND |

- **6867i :** la touche physique Annuaire (`hardkey10`) appelle `*97`.
- **Voyant AirPlay :** touche BLF sur `*884`, état `Custom:AIRPLAY`. Libre = musique disponible, occupé = aucune musique.
- **DECT :** décroche seul pour les annonces avec `account.1.auto_external_intercom = 2`.
- **Changer de ligne sur le 6920 :** flèche droite, choisir la ligne avec haut ou bas, flèche gauche.

### SPA8800

| Prise | Enregistrement | Numéro |
| --- | --- | --- |
| Line 1 (FXO) | Trunk `SPA8800_FXO1` | Ligne fixe |
| FXS 1 | Trunk `SPA8800_FXS1` | 90 |
| FXS 2 | FreePBX, poste 91 | 91 (modem) |
| FXS 3 | FusionPBX | 303 |
| FXS 4 | FusionPBX | 304 |

- **Gains de Line 1 :** −3 vers la ligne, 0 vers la maison. Durée de « Disconnect Tone » : 5 secondes.
- **FXS 2 :** annulation d’écho, fax T.38 et double appel coupés, pour les modems.
- **Identification :** FXS 2 et la ligne fixe ont la même adresse IP. Une règle sur l’en-tête `From`, dans `pjsip.identify_custom.conf`, les distingue.

## 5. Plan de numérotation

### Postes du FreePBX

| Numéro | Poste | Messagerie |
| --- | --- | --- |
| 10 | Groupe maison | Boîte 13 |
| 11 | Tour (logiciel) | Oui |
| 12 | iPhone (logiciel) | Oui |
| 13 | Sangoma, petite chambre | Oui |
| 14 | DECT, petite chambre | Oui |
| 15 | Mitel 6863i | Oui |
| 16 | Mitel 6867i | Oui |
| 17 | Mitel 6920 | Oui |
| 19 | Messages de la ligne fixe | Boîte 19 |
| 20 | Poste d’essai | Non |
| 91 | Prise FXS 2 | Non |
| 1001 à 1003 | Serveur modem | Non |
| 1004 | Modem virtuel du PC d’essai | Non |
| 1005 | Clients modem Windows, Linux et macOS | Non |

- **Groupe 10 :** `ringall`, 20 secondes, postes 11, 13, 14, 15, 16 et 17. Sans réponse : boîte 19 pour un appel de la ligne fixe, boîte 13 sinon.
- **Poste 19 :** ouvre la boîte sans code depuis la maison.

### Sorties

| Composer | Motif | Sortie |
| --- | --- | --- |
| 9 + numéro | `9\|X.` | Ligne fixe Orange |
| 7 + salon | `7\|X.` | Discord (1050 Home Lab, 1234 Zeub) |
| 90 | `90` | Prise FXS 1 |
| 30x | `30X` | FusionPBX |

> [!IMPORTANT]
> Le 15 et le 17 sont des postes internes : ils n’appellent ni le SAMU ni la police. Pour une urgence, utiliser un portable. Le `9` suivi du 112 passe par la ligne fixe, sans essai réel à ce jour.

### Codes

« Privé » indique les codes acceptés dans le menu privé de la ligne fixe.

| Code | Action | Privé |
| --- | --- | --- |
| `*60` | Horloge parlante | Oui |
| `*102` | Annonce sur tous les téléphones | Oui |
| `*271` | Mode nuit : forcer l’état inverse | Oui |
| `*272` | Mode nuit : couper ou remettre en automatique | Oui |
| `*701` | Allumer le PC (Wake-on-LAN) | Oui |
| `*702` | Météo | Oui |
| `*880` | Menu des radios | Oui |
| `*881`, `*882`, `*883` | 1Power, Klassiks, Nostalgie | Oui |
| `*884` | Musique AirPlay | Oui |
| `*885` | Commandes vocales | Non |
| `*97`, `*98` | Messagerie du poste, autre boîte | Non |
| `*80` + poste | Interphone | Non |
| `*76` | Ne pas déranger | Non |
| `*72`, `*73` | Renvoi d’appel : activer, couper | Non |
| `*30` | Bloquer un numéro | Non |
| `70` | Parquer un appel (places 71 à 78, 45 s) | Non |

### Contextes du dialplan

Tous sont dans `/etc/asterisk/extensions_custom.conf`.

| Contexte | Rôle |
| --- | --- |
| `from-internal-custom` | Codes `*60`, `*272`, `*70x`, `*88x` et poste 19 |
| `filtre-contacts` | Tri des appels de la ligne fixe |
| `svi-prive` | Demande du code, puis menu privé |
| `ivr-2-custom` | Touches ajoutées au menu privé |
| `svi-radios` | Menu des radios |
| `svi-retour` | Touche 0 : retour d’un cran |
| `repondeur-maison` | Choix entre les boîtes 19 et 13 |
| `airplay-appel` | Sonnerie au début d’un AirPlay |
| `depuis-fusionpbx` | Numéros permis à FusionPBX |
| `fixe-fusionpbx` | Ligne fixe pour FusionPBX, un appel à la fois |
| `broadcast-announce` | Décrochage automatique pour les annonces |

## 6. Ligne fixe

```mermaid
flowchart TD
    A[Appel entrant] --> B{Démarchage ?}
    B -->|oui| C[Raccroché]
    B -->|non| D{Contact connu ?}
    D -->|non| E[IVR 4 : filtre<br>15 s]
    D -->|oui| H[IVR 1 : accueil<br>1 maison, 2 iPhone, 3 DECT]
    E -->|touche 9| F{Mode nuit ?}
    E -->|rien| C
    F -->|oui| G[IVR 3 : nuit]
    F -->|non| H
    G --> I[Boîte 19]
    H -->|sans réponse| I
    H -->|9| J[Code, puis<br>IVR 2 : privé]
    G -->|9| J
    I --> K[Message audio<br>sur Discord]
```

- **Route entrante :** `_0ZXXXXXXXX` vers `filtre-contacts`.
- **Contacts connus :** groupe « Externes » de Contact Manager, lu par `contactmanager.agi`. Ils ont toujours l’accueil normal, même la nuit. Un numéro masqué passe par le filtre.
- **Notification :** `appel-discord.py` annonce chaque appel accepté, avec le nom si c’est un contact.
- **Répondeur :** `repondeur-discord.path` surveille les boîtes 19 et 13 et envoie chaque nouveau message. Durée maximale : 5 minutes.
- **Démarchage :** préfixes 0162, 0163, 0270, 0271, 0377, 0378, 0424, 0425, 0568, 0569, 0937 à 0939, 0948, 0949 et 09475 à 09479, vers `app-blackhole`.

### Mode nuit

Time Condition 1, de 23 h à 7 h (heure de Paris).

| Valeur de `TC/1` | Effet |
| --- | --- |
| Vide | Horaire automatique |
| `true` ou `false` | Forcé par `*271`, jusqu’au changement d’horaire suivant |
| `false_sticky` | Coupé par `*272`, jusqu’à nouvel ordre |

### Menu privé (IVR 2)

Le code est une clé de la famille `SVI` de la base Asterisk.

| Touche | Action |
| --- | --- |
| 1, 2 | Discord Home Lab, Discord Zeub |
| 3, 4 | Météo, allumer le PC |
| 5 | Radios et AirPlay |
| 6, 7 | Écouter la liste des codes, des postes |
| 8 | Demander un poste FusionPBX (300 à 309) |
| 9, 99 | Modem : Internet (1001), web d’autrefois (1002) |
| 0 | Revenir d’un cran |
| Poste | Appeler directement ce poste |

Les renvois, la messagerie et l’interception en sont exclus, pour limiter les dégâts si le code fuit.

## 7. FusionPBX

Standard d’essai sous FreeSWITCH, relié au FreePBX par le trunk `FusionPBX` (profil externe, port 5080).

| Numéro | Appareil | Messagerie |
| --- | --- | --- |
| 301 | DECT, ligne 2 | Oui |
| 303 | Prise FXS 3 | Non |
| 304 | Prise FXS 4 | Non |
| 305 | Mitel 6863i, ligne 2 | Oui |
| 306 | Mitel 6867i, ligne 2 | Oui |
| 307 | Mitel 6920, ligne 2 | Oui |

Numéros permis depuis un poste FusionPBX :

| Composer | Destination |
| --- | --- |
| 10 à 17, `*60` | Postes du FreePBX, horloge |
| 7 + 4 chiffres | Discord |
| 9 + numéro | Ligne fixe, un appel à la fois |
| `*97` | Messagerie FusionPBX, voix françaises |

Par la ligne fixe, seuls les numéros français en 01 à 07 et 09 et les urgences (15, 17, 18, 112, 114) sont permis. Les 08, les autres numéros courts et l’international sont refusés.

## 8. Serveur modem

`fets-modem` répond aux modems en SIP avec [D-Modem](https://github.com/D-Modem/D-Modem), puis ouvre une session PPP. Le modem du PC se branche sur la prise FXS 2.

| | 1001 | 1002 | 1003 |
| --- | --- | --- | --- |
| Accès | Internet | Web d’autrefois | Internet et maison |
| Utilisateur | `internet` | `internet` | `local` |
| Port SIP | 5060 | 5062 | 5064 |
| Interface | `ppp0` | `ppp1` | `ppp2` |
| Serveur | 192.168.77.1 | 192.168.78.1 | 192.168.79.1 |
| Client | 192.168.77.2 | 192.168.78.2 | 192.168.79.2 |
| DNS | 1.1.1.1, 9.9.9.9 | 192.168.78.1 | 1.1.1.1, 9.9.9.9 |

- **Services :** `dmodemd@N` (modem) et `fets-modem@N` (PPP), avec N = 0, 1 ou 2. Réglages dans `/etc/fets-modem/N.env`.
- **Limites :** un appel à la fois par numéro, coupé après 30 minutes sans activité.
- **Pare-feu :** nftables, table `inet fets`, tout refusé par défaut. Seul `ppp2` atteint `10.19.0.0/16`. Le port 25 sortant est bloqué.
- **1200 bit/s et moins :** temporisations PPP allongées, MTU et MRU à 296.
- **Débits mesurés entre modems logiciels :** 56 000 bit/s en réception, 33 600 bit/s en envoi.

### Web d’autrefois (1002)

nftables redirige le port 80 vers WaybackProxy (8888). `dnsmasq` répond `192.168.78.1` à tous les noms.

| Adresse | Fonction |
| --- | --- |
| `http://annee` | Choisir l’année, de 1996 à aujourd’hui |
| `http://recherche` | Chercher un site dans l’index des archives |

- **Page absente :** la copie la plus proche s’ouvre, même d’une autre année. `http://annee` montre la vraie date des dernières pages.
- **Moteurs d’époque :** la recherche marche aussi dans les vieilles pages de Google, Yahoo et AltaVista.
- **Limites :** HTTP seulement, pas d’autres formulaires que la recherche.

### Composer depuis un modem

| Depuis | Numéro à composer |
| --- | --- |
| Prise FXS 2 | `1001`, `1002` ou `1003` |
| Extérieur, contact connu | `LIGNE,,,,,9,,CODE#,,9` |
| Extérieur, autre numéro | `LIGNE,,,,,9,,,9,,CODE#,,9` |

Finir par `99` au lieu de `9` pour le 1002. Une virgule vaut environ 2 secondes. `ATX3` évite d’attendre la tonalité. Ces séquences sont calculées d’après la durée des messages.

### PC d’essai (VM 117)

Debian 13 avec Xfce et un modem virtuel, poste 1004. Le script `modem/pc/ouvrir-pc.ps1` ouvre son écran.

| Vitesse choisie | Norme | `AT+MS` |
| --- | --- | --- |
| 56000 | V.90 | `90` |
| 33600 | V.34 | `34,0,2400,33600` |
| 28800 | V.34 | `34,0,2400,28800` |
| 14400 | V.32bis | `132,0,4800,14400` |
| 9600 | V.32bis | `132,0,4800,9600` |
| 2400 | V.22bis | `122,0,1200,2400` |
| 1200 | V.22 | `22,0,1200,1200` |
| 300 | V.21 | `21,0,300,300` |

La vitesse est dans `~/.config/modem-vitesse`, lue à chaque appel. Le widget de la barre montre le numéro, la vitesse obtenue et le trafic.

### Clients Windows, Linux et macOS

`modem/client` appelle 1001, 1002 ou 1003 depuis un ordinateur du réseau, sans vrai modem, sans pilote et sans droits administrateur.

```mermaid
flowchart LR
    A[Navigateur séparé] -->|proxy HTTP local| B[fets-modem<br>PPP et TCP/IP]
    B -->|commandes AT| C[dmodemd]
    C -->|SIP, poste 1005| D[FreePBX]
    D --> E[fets-modem<br>1001 à 1003]
```

| Système | Paquet | Essai |
| --- | --- | --- |
| Windows 10 et 11 | `fets-modem-windows.zip` | Appels réels |
| Linux x86_64 | `fets-modem-linux.tar.gz` | Appels réels, Debian 13 |
| macOS 13 et plus | `fets-modem-macos.tar.gz` | Construit, jamais lancé |
| macOS 10.13 à 12, Intel | `fets-modem-high-sierra.tar.gz` | Appels réels, macOS 10.13.6 |

- **Réseau :** PPP (CHAP-MD5) et TCP/IP (gVisor) tournent dans le programme. Les routes et le DNS de l’ordinateur ne changent pas.
- **Poste 1005 :** `alaw`, sans enregistrement SIP. Plusieurs ordinateurs peuvent appeler en même temps, chacun un numéro différent.
- **Icône :** près de l’horloge, avec le débit, l’appel, le raccrochage, la vitesse et les réglages. Elle utilise `osascript` sur Mac et `fyne.io/systray` ailleurs. Sans zone de notification sous Linux, une fenêtre la remplace.
- **Son du modem :** Windows et Linux seulement, `dmodemd` pour Mac est construit sans sortie audio.
- **Navigateur :** Chrome, Edge, Chromium, Brave ou Firefox, avec un profil à part. Il se ferme avec le client. La page de réglages ne s’ouvre qu’à la demande.
- **Réglages :** `%APPDATA%\fets-modem`, `~/.config/fets-modem` ou `~/Library/Application Support/fets-modem`. Mots de passe non chiffrés, lisibles par le seul compte. `journal.txt` y décrit le dernier lancement.
- **Sans fenêtre :** `fets-modem -appel 1002 -proxy 8099`.
- **Construction :** `modem/client/construire.sh` (Go 1.27) crée les paquets dans `modem/client/paquets`, hors du dépôt.
- **High Sierra :** Go 1.20 et gVisor de 2023 (`ancien.mod`), sans corrections de sécurité récentes. `dmodemd` y est compilé par GitHub Actions (`dmodemd-high-sierra.yml`).

## 9. Musique et radios

```mermaid
flowchart LR
    A[iPhone<br>AirPlay] -->|5000| B[shairport-sync]
    B -->|tube /flux| C[relais.py]
    C -->|8069| D[radio-hd<br>ffmpeg]
    D -->|slin16| E[Musique d’attente<br>airplay-hd]
    E --> F[Téléphones]
```

| Classe | Source | Gain |
| --- | --- | --- |
| `1power-hd` | live.powerhitz.com | −3,1 dB |
| `klassiks-hd` | icecast.skyrock.net | −8,1 dB |
| `nostalgie-hd` | streaming.nrjaudio.fm | −4,1 dB |
| `airplay-hd` | fets-host, port 8069 | −7 dB |

- **Format :** mono, 16 kHz, 16 bits. Les Mitel le reçoivent sans compression (L16), le DECT et le Sangoma en G.722.
- **Appel automatique :** le service `airplay-appel` fait sonner les postes 11 et 13 à 17 pendant 25 secondes.
- **Pas d’appel :** en mode nuit, si un poste écoute déjà, ou après une pause de moins de 5 minutes.
- **Titre à l’écran :** « Titre - Artiste ». Les Mitel ont besoin de `sip update callerid: 1`. Constaté le 28 décembre 2026 : le 6920 reçoit le titre, mais ne l’affiche pas.
- **Retard du son :** 1 s au maximum dans le relais, et réserve de `ffmpeg` ramenée à 0,25 s à chaque début. L’AirPlay ajoute environ 2 s.
- **Durée :** une heure au maximum par station depuis le menu des radios.

## 10. Annuaire et photos

Source unique : FreePBX, Admin, Contact Manager, groupe « Externes ».

| Utilisation | Mise à jour |
| --- | --- |
| Touche Annuaire (6920, 6867i) | Immédiate |
| Annuaire distant du Yealink | À l’ouverture |
| Nom affiché, accès à l’accueil | Au prochain appel |
| `directory.csv` des Mitel | Toutes les 10 min, lu au démarrage |

Annuaire en direct, réservé au réseau local (ajouter `&format=yealink` pour le DECT) :

```text
http://10.19.13.1/admin/ajax.php?module=mitelconfig&command=phonebook
```

Photos : `http://10.19.13.1/photos/<numéro>.png`, PNG de 150 x 150, réseau local seulement.

- **Fichiers :** `/var/lib/photos-contacts`, servis par `photos/photos.conf`. Un numéro extérieur sans photo reçoit `externe.png`.
- **Refaire les images :** `python photos/photos.py photos.tar`, puis extraire l’archive dans ce dossier.
- **Réglages :** `image server uri` sur les Mitel, `P23280` sur le Sangoma.

## 11. Reconnaissance vocale

`*885` enregistre la phrase (fin après 2 secondes de silence), `reconnaissance.py` l’envoie à fets-host, puis exécute la commande ou relit le texte.

| Paramètre | Valeur |
| --- | --- |
| Moteur | faster-whisper 1.2.1, modèle `small` |
| Limites du conteneur | 4 cœurs, 2 Go |
| Temps de réponse | Environ 2 s pour une phrase de 3 à 4 s |
| Phrase | 20 s au maximum |
| Phrases par appel | 20 |
| Données | Son traité en local, texte envoyé sur Discord |

| Exemple | Action |
| --- | --- |
| « Mets la radio Nostalgie » | Radio (aussi 1Power, Klassiks) |
| « Mets la musique AirPlay » | AirPlay |
| « Donne-moi la météo » | Météo |
| « Appelle le 6920 » | Poste 17 |
| « Appelle la petite chambre » | Poste 13 |
| « Appelle tout le monde » | Groupe 10 |
| « Appelle le poste 15 » | Le poste indiqué |
| « Au revoir » | Raccroche |

Les mots reconnus sont dans `reconnaissance.py`, listes `RADIOS`, `POSTES`, `METEO` et `QUITTER`. Les numéros extérieurs et les urgences sont exclus.

**Changer de machine** (2 Go de mémoire libre et AVX2) : copier `/root/reconnaissance`, puis :

```bash
# Nouvelle machine : le modèle (486 Mo) se télécharge seul
cd /root/reconnaissance && docker compose up -d --build
# FreePBX : effet immédiat
sed -i 's#^SERVEUR=.*#SERVEUR=http://ADRESSE:8071#' /etc/fets-reconnaissance.conf
# Ancienne machine
cd /root/reconnaissance && docker compose down
```

## 12. Supervision

Zabbix 7.0 : [10.19.13.254:8068](http://10.19.13.254:8068), tableau « Fets ». Les alertes de gravité Moyenne ou plus partent sur Discord.

| Page du tableau | Contenu |
| --- | --- |
| Vue d’ensemble | Appareils, postes, problèmes en cours |
| Ligne fixe | Appels, mode nuit, répondeur, tension |
| Modems et web d’autrefois | État, vitesse, volume, proxy |
| Serveurs et sauvegardes | Proxmox, sauvegardes, services, Internet |

### Relevés

| Machine | Script | Mesures |
| --- | --- | --- |
| FreePBX | `asterisk-etat` | Postes, trunks, tension de la ligne |
| FreePBX | `ligne-fixe-etat` | Appels, mode nuit, répondeur |
| FusionPBX | `fusionpbx-etat` | FreeSWITCH, postes 30x, liaison |
| fets-modem | `modem-etat` | Numéros 1001 à 1003, proxy |
| neptune | `proxmox-etat` | Machines, disque, sauvegardes |
| fets-host | `services-etat` | Conteneurs Docker |

Les scripts sont dans `/usr/local/bin` et répondent en JSON à l’agent Zabbix (10050). Aucun numéro de téléphone ni adresse de site n’est enregistré.

### Principales alertes

| Domaine | Seuil |
| --- | --- |
| Ligne fixe | Tension proche de 0 V, ou occupée plus de 2 h |
| Modem | Service arrêté 5 min, ou 5 mots de passe refusés |
| Sauvegarde | Échec, ou aucune depuis 30 h |
| Machine sans copie récente | Plus de 12 h |
| Stockage | Rempli à plus de 90 % |
| Disque du Proxmox | Erreurs, usure à 90 %, ou 75 °C pendant 30 min |
| Processeur du Proxmox | 90 °C pendant 10 min |
| Internet, routeur | Aucune réponse pendant 3 min |
| Discord | Injoignable pendant 5 min |

### Surveillance de Zabbix et résumé

| Service | Machine | Fonctionnement |
| --- | --- | --- |
| `guetteur-zabbix` | FreePBX | Toutes les 5 min : prévient sur Discord si Zabbix est muet depuis 10 min |
| `resume-quotidien` | fets-host | 9 h : appels, modems, sauvegarde et problèmes de la veille |

### Ajouter les relevés à Zabbix

Les scripts demandent le mot de passe Admin et peuvent être relancés : ils ne créent que ce qui manque.

```bash
# Sur fets-host
python3 -I /root/supervision/ajouter-supervision.py
python3 -I /root/supervision/ajouter-fusionpbx.py
```

## 13. Sauvegardes

| Paramètre | Valeur |
| --- | --- |
| Outil | `vzdump`, mode snapshot, compression zstd |
| Horaire | Chaque nuit à 1 h 30, rattrapée si elle est manquée |
| Contenu | Toutes les machines, sauf le modèle 9000 |
| Destination | Stockage distant `hetzner-sftp` |
| Conservation | 7 jours, 4 semaines, 2 mois |

**Restaurer :** Proxmox, stockage `hetzner-sftp`, onglet Backups, bouton Restore. Choisir un autre VMID pour garder l’original.

Les copies faites avant chaque modification sont dans `/root/backup-*` sur le FreePBX, donc sur le même disque.

## 14. Exploitation

**FreePBX : état et relecture d’un poste**

```bash
asterisk -rx "pjsip show contacts"
asterisk -rx "pjsip send notify aastra-check-cfg endpoint 16"
```

**FreePBX : changer le code du menu privé**

```bash
asterisk -rx "database put SVI NOUVEAU_CODE 1"
asterisk -rx "database del SVI ANCIEN_CODE"
```

**FreePBX : couper, puis remettre l’appel automatique AirPlay**

```bash
asterisk -rx "database put AIRPLAY appel 0"
asterisk -rx "database del AIRPLAY appel"
```

**FreePBX : mettre à jour le module Mitel Control**

```bash
cd /root/Mitel_Control && ./update.sh
```

**fets-host : relancer un service**

```bash
cd /root/airplay && docker compose restart
cd /root/supervision && docker compose restart
```

**fets-host : voir le résumé quotidien sans l’envoyer**

```bash
/root/supervision/resume-quotidien.py --afficher
```

**neptune : mots de passe du serveur modem** (lire, puis changer)

```bash
pct exec 116 -- cat /root/acces-modem.txt
pct exec 116 -- /usr/local/bin/modem-mot-de-passe internet
pct exec 116 -- /usr/local/bin/modem-mot-de-passe local
```

**fets-modem : suivre un appel**

```bash
journalctl -f -u 'dmodemd@*' -u 'fets-modem@*' -u wayback
```

## 15. Dépannage

| Symptôme | Vérification |
| --- | --- |
| Un poste ne sonne plus | `pjsip show contacts` : l’adresse doit être celle du téléphone |
| Discord muet | `pjsip show registrations` : état « Registered » |
| Un contact tombe sur le filtre | Son numéro manque dans le groupe « Externes » |
| Un réglage de Mitel n’apparaît pas | Forcer la relecture, ou redémarrer le poste |
| La ligne fixe raccroche seule | SPA8800, « Last PSTN Disconnect Reason » |
| « Téléphones » absent d’AirPlay | `docker compose ps` dans `/root/airplay` |
| AirPlay ne fait pas sonner | Mode nuit, ou `journalctl -u airplay-appel` |
| Pas de message vocal sur Discord | `journalctl -u repondeur-discord` |
| Le modem ne se connecte pas | Journal de `dmodemd@N`, puis une vitesse plus basse |
| Page absente au 1002 | `journalctl -u wayback` : `[+]` = copie remplacée |
| Zabbix injoignable | `docker ps` sur fets-host |
| FusionPBX muet | `fs_cli -x "sofia status"` |

Limites connues :

- La voix d’un portable qui passe par la ligne fixe reste moyenne pendant les annonces.
- Le FreePBX n’envoie pas d’e-mail (port 25 bloqué) : les notifications passent par Discord.

## 16. Fichiers et services

### FreePBX

| Emplacement | Contenu |
| --- | --- |
| `/etc/asterisk/extensions_custom.conf` | Dialplan |
| `/etc/asterisk/musiconhold_custom.conf` | Radios et AirPlay |
| `/etc/asterisk/confbridge_custom.conf` | Voix des annonces |
| `/etc/asterisk/pjsip.identify_custom.conf` | Règle de la prise FXS 2 |
| `/tftpboot` | Réglages des téléphones |
| `/var/lib/asterisk/agi-bin` | Horloge, météo, voix, Discord |
| `/var/lib/asterisk/sounds/custom` | Messages des menus (voix Piper) |
| `/usr/local/bin` | Relevés, `radio-hd`, `airplay-appel` |

Services : `freepbx`, `tftpd-hpa`, `airplay-appel`, `repondeur-discord.path`, `guetteur-zabbix.timer`, `zabbix-agent`, `fail2ban`.

### fets-host

| Emplacement | Contenu |
| --- | --- |
| `/root/airplay` | Récepteur AirPlay et relais |
| `/root/supervision` | Zabbix, scripts d’ajout, résumé |
| `/root/reconnaissance` | Reconnaissance vocale |
| `/root/Mitel_Control` | Mitel Control, copie du dépôt |

Services : un projet Docker Compose par dossier, `resume-quotidien.timer`, `zabbix-agent`.

### fets-modem

| Emplacement | Contenu |
| --- | --- |
| `/opt/dmodem` | Modem logiciel |
| `/opt/wayback` | WaybackProxy et `fets-wayback.py` |
| `/etc/fets-modem` | Réglages des trois numéros |
| `/etc/nftables.conf` | Pare-feu |

Services : `dmodemd@0` à `@2`, `fets-modem@0` à `@2`, `wayback`, `dnsmasq`, `nftables`, `zabbix-agent`.

### Ce dépôt

| Dossier | Contenu |
| --- | --- |
| Racine | Application web Mitel Control (Flask) |
| `freepbx/` | Module FreePBX |
| `airplay/`, `horloge/`, `photos/` | Musique, horloge, photos |
| `reconnaissance/`, `repondeur/` | Voix, notifications d’appel |
| `modem/`, `modem/pc/` | Serveur modem, PC d’essai |
| `supervision/` | Zabbix, relevés, guetteur, résumé |
| `yealink/` | Modèle de la base DECT |
