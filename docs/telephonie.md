# FETS : Fauwzk Engineering Telephony Services

Téléphonie de mon home lab, au 22 décembre 2026. Adresses et noms propres à mon réseau.

## Vue d’ensemble

Tout passe par un FreePBX 17 qui relie six téléphones, la ligne fixe Orange et Discord. Une machine virtuelle dédiée, fets-host, héberge la supervision, la musique AirPlay, la reconnaissance vocale et Mitel Control.

| Appareil | Adresse | Rôle |
| --- | --- | --- |
| FreePBX (Asterisk 22, conteneur Proxmox) | [10.19.13.1](http://10.19.13.1/admin) | Standard, menus vocaux, annuaire, fichiers des Mitel (TFTP) |
| SPA8800 | 10.19.13.2 | Passerelle de la ligne fixe (Line 1) et prises analogiques |
| Switch HP | 10.19.13.3 | Réseau et alimentation des téléphones |
| A5000 | 10.19.13.5 | Ancien standard, éteint ; ses lignes 213 et 214 sont désactivées |
| Mitel 6867i | 10.19.13.10 | Poste 16 |
| Mitel 6863i | 10.19.13.11 | Poste 15 |
| Yealink W70B | 10.19.13.12 | Base DECT, poste 14 |
| Sangoma S705 | 10.19.13.13 | Poste 13 |
| Mitel 6920 | 10.19.13.14 | Poste 17 |
| fets-modem (conteneur Proxmox) | 10.19.13.253 | Internet par modem, postes 1001 à 1003 |
| fets-pc-modem (machine virtuelle Proxmox 117) | 10.19.13.252 | PC d’essai avec modem virtuel, poste 1004 |
| fets-host (machine virtuelle Proxmox) | 10.19.13.254 | [Zabbix](http://10.19.13.254:8068), [Mitel Control](http://10.19.13.254:8067), AirPlay (port 8069), reconnaissance vocale (port 8071) |

## Inventaire

Versions relevées sur les appareils le 22 décembre 2026.

| Appareil | Version |
| --- | --- |
| Mitel 6920 | 6.6.0.83 |
| Mitel 6867i | 5.0.0.2039 |
| Mitel 6863i | 5.1.0.2051 |
| Yealink W70B | 146.85.65.4 |
| Sangoma S705 | 3.0.4.88 |
| Cisco SPA8800 | 6.1.11 (matériel 1.4.0) |
| Switch HP 2520-8-PoE (J9137A) | Non relevée |
| A5000 | Éteint, non relevée |

| Machine | Logiciel | Version |
| --- | --- | --- |
| FreePBX | Debian | 12 |
| FreePBX | FreePBX (framework) | 17.0.35 |
| FreePBX | Asterisk | 22.12.0 |
| FreePBX | PHP | 8.2.37 |
| FreePBX | Module Mitel Control | 17.0.5 |
| FreePBX | Agent Zabbix | 6.0.14 |
| fets-fusionpbx | FusionPBX | 5.6 |
| fets-fusionpbx | FreeSWITCH | 1.11.5 |
| fets-host | Debian | 12 |
| fets-host | Docker | 29.10.2 |
| fets-host | Zabbix | 7.0.33 |
| fets-host | PostgreSQL | 16.16 |
| fets-host | shairport-sync (AirPlay) | 4.3.7 |
| fets-host | faster-whisper (voix) | 1.2.1 |
| fets-host | Mitel Control | commit 63379ee |

Le FreePBX a 4 cœurs et 6 Go de mémoire, fets-host 6 cœurs, 4 Go de mémoire et 11 Go de disque.

## Numéros

Le 10 fait sonner la maison pendant 20 secondes : postes 11, 13, 14, 15, 16 et 17. Sans réponse, l’appel va au répondeur.

| Numéro | Poste | Messagerie |
| --- | --- | --- |
| 10 | Groupe maison | Boîte 13 |
| 11 | Tour | Oui |
| 12 | iPhone | Oui |
| 13 | Sangoma, petite chambre | Oui |
| 14 | DECT, petite chambre | Oui |
| 15 | Mitel 6863i | Oui |
| 16 | Mitel 6867i | Oui |
| 17 | Mitel 6920 | Oui |
| 20 | Poste de test | Non |
| 91 | Prise analogique 2 du SPA8800, réglée pour un modem | Non |
| 1000 | Modem | Non |
| 1001 | Internet par modem | Non |
| 1002 | Web d’autrefois par modem | Non |
| 1003 | Internet et réseau local par modem | Non |
| 1004 | PC d’essai, modem virtuel (il appelle, on ne l’appelle pas) | Non |

Composer le 19 ouvre les messages de la ligne fixe, sans code, depuis un poste de la maison. Un appel de la ligne fixe vers le 10 sans réponse arrive aussi dans la boîte 19 ; un appel interne ou Discord arrive dans la boîte 13.

Pour appeler vers l’extérieur, composer un préfixe puis le numéro :

| Préfixe | Sortie |
| --- | --- |
| 9 | Ligne fixe Orange |
| 7 | Discord (71050 : Home Lab, 71234 : Zeub) |
| 90 | Prise analogique 1 du SPA8800 |
| 30x | Postes du FusionPBX (301 à 307) |
| 70, 71, 72 | Parquer un appel, puis le reprendre en place 71 ou 72 |

### FusionPBX

Un deuxième standard, FusionPBX (10.19.13.20), sert aux essais. Il est relié au FreePBX par un trunk.

| Numéro | Appareil | Messagerie |
| --- | --- | --- |
| 301 | DECT, ligne 2 | Oui |
| 303 | Prise analogique 3 du SPA8800 | Non |
| 304 | Prise analogique 4 du SPA8800 | Non |
| 305 | Mitel 6863i, ligne 2 | Oui |
| 306 | Mitel 6867i, ligne 2 | Oui |
| 307 | Mitel 6920, ligne 2 | Oui |

Depuis un poste FusionPBX :

- **Postes du FreePBX :** 10 à 17, et \*60 pour l’horloge.
- **Discord :** 7 puis les quatre chiffres du salon.
- **Ligne fixe :** 9 puis le numéro, un seul appel à la fois. Les 08, les numéros courts (sauf urgences) et l’international sont refusés.
- **Messagerie :** \*97, avec des voix françaises. Elle est séparée de celle du FreePBX.

Pour changer de ligne sur le 6920 : flèche droite depuis l’accueil, choisir la ligne avec haut ou bas, puis flèche gauche.

### Internet par modem

Un conteneur Proxmox à part, fets-modem (10.19.13.253), répond aux modems en SIP avec [D-Modem](https://github.com/D-Modem/D-Modem). Le modem du PC se branche sur la prise FXS 2 du SPA8800.

| Numéro à composer | Accès |
| --- | --- |
| 1001 | Internet d’aujourd’hui |
| 1002 | Web d’autrefois : l’adresse normale d’un site ouvre sa version de l’année choisie |
| 1003 | Internet et réseau de la maison, avec l’utilisateur `local` |

- **Windows 98 :** Accès réseau à distance, numéro 1001 ou 1002 avec l’utilisateur `internet`, ou 1003 avec `local`. Le modem ne doit pas attendre la tonalité si elle n’est pas reconnue (commande `ATX3`).
- **Mot de passe :** sur le Proxmox, `pct exec 116 -- cat /root/acces-modem.txt`. Pour le changer : `pct exec 116 -- /usr/local/bin/modem-mot-de-passe internet` (ou `local`).
- **Changer d’année :** connecté au 1002, ouvrir `http://annee` et cliquer sur une année, de 1996 à aujourd’hui. Le choix est gardé. La page montre aussi la vraie date des dernières pages ouvertes.
- **Page absente cette année-là :** la copie la plus proche s’ouvre, même si elle date d’une autre année.
- **Chercher un site :** ouvrir `http://recherche`, ou chercher dans une vieille page de Google, Yahoo ou AltaVista. Les résultats viennent de l’index des archives.
- **Limites du 1002 :** pages en http seulement, pas d’autres formulaires que la recherche, ni de messagerie.
- **Un appel à la fois par numéro**, coupé après 30 minutes sans activité.
- **Depuis l’extérieur :** le modem compose `LIGNE,,,,,9,,CODE#,,9` (un contact) ou `LIGNE,,,,,9,,,9,,CODE#,,9` (un autre numéro). Finir par 99 pour le web d’autrefois. Une virgule vaut environ 2 secondes. Pas encore essayé avec un vrai modem.
- **Réseau :** seul le 1003 donne accès aux appareils de la maison, par leur adresse IP.
- **PC d’essai :** une machine virtuelle Debian 13 (Xfce) avec un modem virtuel. Ouvrir son écran avec `modem/pc/ouvrir-pc.ps1`, puis double-cliquer sur Internet (1001), Web d’autrefois (1002) ou Internet et maison (1003). « Raccrocher » termine l’appel. « Chercher un site » et « Choisir l’année » proposent d’appeler le 1002 s’il n’est pas connecté. Elle ne démarre pas toute seule avec le Proxmox.
- **Vitesse du PC d’essai :** l’icône « Vitesse du modem », ou un clic sur le widget de la barre, limite les appels suivants : 56000, 33600, 28800, 14400, 9600, 2400, 1200 ou 300 bit/s. Le widget montre le numéro appelé, la vitesse obtenue et le trafic ; le détail apparaît en passant la souris dessus.

## Codes et touches

Tous les codes marchent depuis un poste de la maison. Le menu privé de la ligne fixe n’accepte que ceux marqués « Oui ».

| Code | Action | Menu privé |
| --- | --- | --- |
| \*102 | Annonce sur tous les téléphones ; Mitel : décrochage automatique | Oui |
| \*271 | Mode nuit : activer ou couper | Oui |
| \*272 | Mode nuit de la ligne fixe : couper jusqu’à nouvel ordre, ou remettre en automatique | Oui |
| \*60 | Horloge parlante : heure, date, puis trois tops (0 pour quitter) | Oui |
| \*701 | Allumer le PC | Oui |
| \*702 | Météo | Oui |
| \*880 | Menu des radios | Oui |
| \*881, \*882, \*883 | 1Power, Klassiks, Nostalgie | Oui |
| \*884 | Musique AirPlay | Oui |
| \*97 | Écouter sa messagerie | Non |
| \*98 | Écouter une autre boîte | Non |
| \*80 + poste | Interphone | Non |
| \*76 | Ne pas déranger | Non |
| \*72, \*73 | Activer, couper le renvoi d’appel | Non |
| \*30 | Bloquer un numéro | Non |

\*885 ouvre les commandes vocales. Il n’est pas accessible depuis le menu privé.

Les renvois et la messagerie sont exclus du menu privé pour limiter les dégâts si son code fuit.

### Touches des Mitel

- **DECT :** ses réglages (annonces, annuaire, heure, langue, son) viennent de `yealink/w70b.cfg`, relu toutes les heures. Il décroche seul pour les annonces grâce à `account.1.auto_external_intercom = 2`, avec un seul combiné associé à la ligne.
- **6867i :** la touche physique Annuaire (`hardkey10`) appelle la messagerie `*97` ; l’annuaire reste en bas de l’écran.
- **Mitel :** ils relisent leur fichier chaque nuit vers 4 h (`auto resync mode: 1`).
- **6920 et 6867i :** lignes Discord et Fixe, voyants des autres postes, DND, Météo, PC, Parquer, places 71 et 72, Interphone, trois radios, Nuit, Annonce, AirPlay, et Annuaire en bas de l’écran. Le 6867i a aussi Messages (\*97), Journal et Bis en bas de l’écran.
- **6863i :** voyants des postes 17 et 14, et DND. Ses trois touches sont prises.
- **Voyant AirPlay :** libre quand une musique est disponible, occupé sinon. Il marche sur tout téléphone avec une touche BLF réglée sur \*884.

## Ligne fixe

```mermaid
flowchart TD
    A[Appel sur la ligne fixe] --> B{Démarchage ?}
    B -->|oui| C[Raccroché]
    B -->|non| D{Contact connu ?}
    D -->|non| E[Menu silencieux<br>15 s, sinon raccroche]
    D -->|oui| F{Mode nuit ?}
    E -->|touche 9| F
    F -->|oui| G[Message de nuit]
    F -->|non| H[Accueil<br>1 maison, 2 iPhone, 3 DECT]
    G --> I[Répondeur<br>message envoyé sur Discord]
    H --> I
    H -->|9| J[Menu privé<br>protégé par un code]
```

Sans choix ou sans réponse à l’accueil, l’appel va au répondeur. La nuit, la touche 9 mène aussi au menu privé pendant le message.

- **Contacts connus :** numéros du groupe « Externes » de Contact Manager. Les numéros masqués passent par le menu silencieux.
- **Démarchage :** les préfixes officiels sont raccrochés (0162, 0163, 0270, 0271, 0377, 0378, 0424, 0425, 0568, 0569, 0937 à 0939, 09475 à 09479, 0948, 0949).
- **Mode nuit :** de 23 h à 7 h, heure de Paris. \*271 ou la touche Nuit force l’état jusqu’au changement d’horaire suivant. \*272 le coupe jusqu’à nouvel ordre, sans faire sonner l’AirPlay la nuit. Les contacts du groupe « Externes » ont toujours l’accueil normal, même la nuit.
- **Répondeur :** boîte 19, réservée à la ligne fixe. Chaque nouveau message est envoyé en audio sur Discord, comme ceux de la boîte 13.
- **Appel reçu :** chaque appel de la ligne fixe est annoncé sur Discord, avec le numéro et le nom si c’est un contact. Les numéros de démarchage bloqués ne sont pas annoncés.

### Menu privé

| Touche | Action |
| --- | --- |
| 1, 2 | Discord Home Lab, Discord Zeub |
| 3 | Météo, puis retour au menu |
| 4 | Allumer le PC, puis retour au menu |
| 5 | Radios et AirPlay |
| 6 | Écouter la liste des codes étoile |
| 7 | Écouter la liste des postes |
| 8 | Demander un poste FusionPBX (300 à 309), puis l’appeler |
| 9 | Modem : Internet (1001) |
| 99 | Modem : web d’autrefois (1002) |
| 0 | Revenir en arrière |
| Numéro de poste | Appeler ce poste directement |

Dans tous les sous-menus, 0 revient d’un cran : de la musique au menu des radios, puis au menu privé, puis à l’accueil.

## Musique

Pour envoyer de la musique, choisir « Téléphones » dans le menu AirPlay de l’iPhone. Le volume se règle sur le téléphone.

- **Titre à l’écran :** le téléphone qui écoute affiche « Titre - Artiste », mis à jour à chaque morceau. Les Mitel ont besoin de `sip update callerid: 1` dans leur fichier.
- **Appel automatique :** quand la musique commence, les postes 11 et 13 à 17 sonnent 25 secondes. Le premier qui décroche écoute.
- **Pas d’appel :** en mode nuit, si un téléphone écoute déjà, ou après une pause de moins de 5 minutes.
- **Écouter plus tard :** \*884, ou touche 4 du menu des radios. Plusieurs postes peuvent écouter ensemble.
- **Radios :** 1Power, Nostalgie et Klassiks, par \*880 ou en direct. Elles servent aussi de musique d’attente.

Les Mitel reçoivent le son sans compression (L16, 16 kHz mono). Le DECT et le Sangoma utilisent le G722. Cette limite vient des téléphones : au-delà, il faut une enceinte.

## Photos des contacts

Le 6867i, le 6920 et le Sangoma demandent une image selon le numéro : `http://10.19.13.1/photos/<numéro>.png` (PNG 150 x 150, réseau local seulement). Un numéro extérieur sans photo affiche « Ligne fixe ».

- **Fichiers :** `/var/lib/photos-contacts` sur le FreePBX, servis par `photos/photos.conf`.
- **Refaire les images :** `python photos/photos.py photos.tar` sous Windows, puis extraire l’archive dans ce dossier.
- **Ajouter quelqu’un :** déposer une image nommée d’après son numéro, par exemple `0612345678.png`.
- **Réglage des téléphones :** `image server uri` sur les Mitel, `P23280` sur le Sangoma. L’End Point Manager remet l’ancienne adresse si on régénère le fichier du Sangoma.

## Annuaire

Les contacts se gèrent à un seul endroit : FreePBX, menu Admin, Contact Manager, groupe « Externes ».

| Où ils apparaissent | Mise à jour |
| --- | --- |
| Touche Annuaire du 6920 et du 6867i | Immédiate |
| Annuaire distant du Yealink | À l’ouverture de l’annuaire |
| Nom affiché lors d’un appel | Au prochain appel |
| Accès direct à l’accueil | Au prochain appel |
| Annuaire copié dans les Mitel (directory.csv) | Fichier refait toutes les 10 minutes, lu au redémarrage du téléphone |

Adresses de l’annuaire en direct, accessibles seulement depuis le réseau local :

- **Mitel :** `http://10.19.13.1/admin/ajax.php?module=mitelconfig&command=phonebook`
- **Yealink :** la même adresse, suivie de `&format=yealink`

## Reconnaissance vocale

Composer \*885, parler après le bip, puis se taire deux secondes. Le téléphone répond « D’accord », exécute la commande ou relit le texte, et l’envoie sur Discord.

Après une radio (touche 0) ou la météo, le téléphone dit « Je vous écoute » et attend la commande suivante. Sans parole pendant 25 secondes environ, il raccroche.

| Exemple de phrase | Action |
| --- | --- |
| « Mets la radio Nostalgie » | Lance la radio (aussi 1Power et Klassiks) |
| « Mets la musique AirPlay » | Lance AirPlay |
| « Mets la radio » | Menu des radios |
| « Donne-moi la météo » | Bulletin météo |
| « Appelle le 6920 » | Poste 17 (aussi 6867 et 6863) |
| « Appelle la petite chambre » | Poste 13 |
| « Appelle le téléphone sans fil » | Poste 14 |
| « Appelle mon iPhone » | Poste 12 |
| « Appelle la tour » | Poste 11 |
| « Appelle tout le monde » | Groupe maison, 10 |
| « Appelle le poste 15 » | Le poste indiqué |
| « Quitter » ou « Au revoir » | Raccroche |

Les numéros extérieurs et les urgences ne peuvent pas être appelés à la voix.

Les mots reconnus se modifient dans /var/lib/asterisk/agi-bin/reconnaissance.py, listes RADIOS, POSTES, METEO et QUITTER.

- **Moteur :** faster-whisper 1.2.1, modèle small, sur fets-host. Le son reste sur le réseau local ; seul le texte part sur Discord.
- **Temps de réponse :** environ 2 secondes pour une phrase de 3 à 4 secondes.
- **Mémoire :** 1,1 Go utilisé, 2 Go au maximum.
- **Limite :** 20 secondes par phrase, vingt phrases relues par appel.

### Changer de machine

Prévoir 2 Go de mémoire libre. Le processeur doit avoir AVX2 (type « host » dans Proxmox).

1. Copier le dossier /root/reconnaissance de fets-host sur la nouvelle machine.
2. Sur la nouvelle machine, démarrer le service. Le modèle (486 Mo) se télécharge tout seul.
3. Sur le FreePBX, indiquer la nouvelle adresse. L’effet est immédiat.
4. Essayer \*885, puis arrêter l’ancien service sur fets-host.

```bash
# 2. nouvelle machine
cd /root/reconnaissance && docker compose up -d --build
# 3. FreePBX
sed -i 's#^SERVEUR=.*#SERVEUR=http://NOUVELLE_ADRESSE:8071#' /etc/fets-reconnaissance.conf
# 4. fets-host
cd /root/reconnaissance && docker compose down
```

## Supervision

Zabbix surveille le FreePBX, le FusionPBX, le SPA8800, le switch, les Mitel, la base DECT, le serveur modem et le proxy du web d’autrefois. Le tableau de bord « Fets » est à l’adresse [10.19.13.254:8068](http://10.19.13.254:8068).

FusionPBX a son agent (port 10050, ouvert pour fets-host seulement) et son relevé (`fusionpbx-etat`). Pour le remettre dans Zabbix s’il en a été retiré (le mot de passe Admin est demandé) :

```bash
# Sur fets-host
python3 -I /root/supervision/ajouter-fusionpbx.py
```

Le tableau a trois pages : la vue d’ensemble, « Ligne fixe » (appel en cours, appels du jour, mode nuit, répondeur, tension) et « Modems et web d’autrefois » (état, vitesse, durée et volume de chaque numéro, activité du proxy). Aucun numéro de téléphone ni adresse de site n’est enregistré. Les relevés viennent de `ligne-fixe-etat` (FreePBX) et de `modem-etat` (fets-modem). Pour ajouter ces pages, ou les remettre si elles ont été supprimées :

```bash
# Sur fets-host
python3 -I /root/supervision/ajouter-ligne-modem.py
```

Deux types d’alertes arrivent sur Discord :

- les pannes et leur fin, envoyées par Zabbix ;
- les messages du répondeur, envoyés par le FreePBX.

## Opérations courantes

Les commandes se lancent en root sur le FreePBX, sauf indication contraire.

**Changer le code du menu privé** (remplacer les deux valeurs) :

```bash
asterisk -rx "database put SVI NOUVEAU_CODE 1"
asterisk -rx "database del SVI ANCIEN_CODE"
asterisk -rx "database show SVI"
```

**Couper l’appel automatique AirPlay**, puis le remettre :

```bash
asterisk -rx "database put AIRPLAY appel 0"
asterisk -rx "database del AIRPLAY appel"
```

**Mettre à jour le module Mitel Control :**

```bash
cd /root/Mitel_Control && ./update.sh
```

**Relancer l’AirPlay ou Zabbix** (sur fets-host) :

```bash
cd /root/airplay && docker compose restart
cd /root/supervision && docker compose restart
```

**Modifier un réglage de Mitel :** changer le poste dans le module Mitel Control du FreePBX, puis « Reboot Selected ». En ligne de commande : `asterisk -rx "pjsip send notify aastra-check-cfg endpoint 16"`. Le téléphone ne redémarre que si son fichier a changé ; pour le forcer, donner son mot de passe web.

## Dépannage

| Symptôme | À vérifier |
| --- | --- |
| Un poste ne reçoit plus d’appels | `asterisk -rx "pjsip show contacts"` : l’adresse doit être celle du téléphone. Un même numéro enregistré sur deux appareils bloque le poste. |
| « Téléphones » absent de la liste AirPlay | iPhone sur le même réseau, puis `docker compose ps` dans /root/airplay |
| Les téléphones ne sonnent pas au début d’un AirPlay | Mode nuit, pause de moins de 5 minutes, ou `journalctl -u airplay-appel` |
| Un contact tombe sur le menu silencieux | Son numéro doit être dans le groupe « Externes » |
| Une touche ou un réglage de Mitel n’apparaît pas | Redémarrer le téléphone |
| Pas de message vocal sur Discord | `journalctl -u repondeur-discord` |
| La ligne fixe raccroche toute seule | Page du SPA8800, « Last PSTN Disconnect Reason ». Si « Disconnect Tone », allonger Disconnect Tone de Line 1 (5 secondes) |
| Écho ou volume de la ligne fixe | Gains de Line 1 sur le SPA8800 : −3 vers la ligne, 0 vers la maison |
| Le modem ne se connecte pas | Sur fets-modem : `journalctl -u 'dmodemd@*' -u 'fets-modem@*'`. Essayer une vitesse plus basse sur le PC |
| Zabbix ou AirPlay injoignable | État des services : `docker ps` sur fets-host |

## Fichiers et services

| Machine | Emplacement | Contenu |
| --- | --- | --- |
| FreePBX | /etc/asterisk/extensions\_custom.conf | Menu privé, radios, AirPlay, filtre des contacts, codes 70x et 88x |
| FreePBX | /etc/asterisk/musiconhold\_custom.conf | Flux des radios et de l’AirPlay |
| FreePBX | /etc/asterisk/confbridge\_custom.conf | Réglage de la voix pendant les annonces |
| FreePBX | /tftpboot | Un fichier .cfg par Mitel, nommé par adresse MAC |
| FreePBX | /var/lib/asterisk/sounds/custom et fr/custom | Messages vocaux des menus (voix Piper) |
| FreePBX | /var/lib/asterisk/agi-bin | horloge.py, meteo.py, reconnaissance.py et appel-discord.py |
| FreePBX | /usr/local/bin | radio-hd, airplay-appel, repondeur-discord, asterisk-etat, ligne-fixe-etat |
| FreePBX | /root/Mitel\_Control | Copie du dépôt, pour les mises à jour |
| fets-host | /root/airplay | Récepteur AirPlay et relais (port 8069, réservé au FreePBX) |
| fets-host | /root/supervision | Zabbix |
| fets-host | /root/reconnaissance | Reconnaissance vocale (port 8071, réservé au FreePBX) |
| fets-host | /root/Mitel_Control | Application web Mitel Control (port 8067) |
| fets-modem | /opt/dmodem, /opt/wayback et /etc/fets-modem | Modem logiciel, proxy WaybackProxy et comptes SIP (fichiers d’origine dans `modem/`) |
| fets-modem | /usr/local/bin/modem-etat | Relevé des modems et du proxy pour Zabbix |
| fets-pc-modem | /opt/dmodem, /etc/ppp et ~/.config/modem.env | Modem virtuel et icônes (fichiers d’origine dans `modem/pc/`, à installer avec `installer.sh`) |
| GitHub | Ce dépôt | Application web, module FreePBX, AirPlay, supervision, reconnaissance vocale et documentation |

Services du FreePBX : `freepbx`, `tftpd-hpa`, `airplay-appel`, `repondeur-discord.path`, `zabbix-agent`.

Les sauvegardes faites avant chaque modification sont dans /root/backup-\* sur le FreePBX. Elles sont sur la même machine : elles ne protègent pas d’une panne de disque.

## À faire

**Urgences : garder un portable à portée.** Composer 15 ou 17 fait sonner un Mitel, pas le SAMU ni la police. Le 9 suivi du 112 devrait sortir par la ligne fixe, mais cela n’a jamais été testé.

- [ ] Créer une sauvegarde automatique du FreePBX sur une autre machine
- [ ] Réserver les adresses DHCP du W70B et du 6863i
- [ ] Activer l’interphone automatique sur le combiné DECT et l’essayer avec \*102

Limites connues :

- La voix d’un portable qui passe par la ligne fixe reste moyenne pendant les annonces.
- Le FreePBX ne peut pas envoyer d’e-mail (port 25 bloqué) : les notifications passent par Discord.
