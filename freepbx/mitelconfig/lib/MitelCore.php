<?php
namespace Mitelconfig;

/** Erreur métier dont le message peut être affiché tel quel à l'utilisateur. */
class OpError extends \Exception {}

/** Le téléphone a coupé la connexion après réception de la requête (il redémarre). */
class PhoneDropped extends \Exception {}

/**
 * Portage de mitel_core.py, sans dépendance à FreePBX : schémas, fichiers .cfg du dossier TFTP,
 * inventaire et actions sur les téléphones.
 */
class MitelCore {
	private const WALLPAPER_NAME = 'fond_leger.png';
	private const DIRECTORY_NAME = 'directory.csv';
	private const REBOOT_XML = '<AastraIPPhoneExecute><ExecuteItem URI="Command: Reset"/></AastraIPPhoneExecute>';
	private const REBOOT_CONFIRM_SECONDS = 15;
	private const NOTIFY_CONFIRM_SECONDS = 30; // le téléphone relit d'abord ses fichiers

	// Les Mitel attendent un code de leur annexe A (« FR-Paris »). Le firmware 6.x ignore les
	// chaînes POSIX (« CET-1CEST,M3.5.0,M10.5.0 ») et reste en UTC : conversion au chargement.
	private const POSIX_TZ = [
		'CET-1CEST' => 'FR-Paris', 'MET-1MEST' => 'FR-Paris', 'CET-1' => 'FR-Paris',
		'WET0WEST' => 'PT-Lisbon', 'GMT0BST' => 'GB-London', 'IST-1GMT0' => 'IE-Dublin',
		'EET-2EEST' => 'GR-Athens', 'MSK-3' => 'RU-Moscow',
		'EST5EDT' => 'US-Eastern', 'CST6CDT' => 'US-Central', 'MST7MDT' => 'US-Mountain',
		'PST8PDT' => 'US-Pacific', 'AKST9AKDT' => 'US-Alaska', 'HST10' => 'US-Hawaii',
		'AST4' => 'MQ-Martinique', 'AST4ADT' => 'CA-Atlantic', 'NST3:30NDT' => 'CA-Newfoundland',
		'<-03>3' => 'GF-Cayenne', '<+04>-4' => 'MU-Mauritius',
	];

	private $tftpDir;
	private $schemaDir;

	public function __construct($tftpDir, $schemaDir) {
		$this->tftpDir = rtrim($tftpDir, '/');
		$this->schemaDir = $schemaDir;
	}

	// --- Schémas ---------------------------------------------------------------

	public function listModels() {
		$names = array_map(static fn($f) => basename($f, '.json'), glob($this->schemaDir . '/*.json') ?: []);
		$names = array_values(array_diff($names, ['generic']));
		sort($names, SORT_STRING);
		return $names;
	}

	public function loadSchema($name) {
		if ($name !== 'generic' && !in_array($name, $this->listModels(), true)) {
			throw new OpError("Unknown model: $name");
		}
		$schema = json_decode((string) file_get_contents("{$this->schemaDir}/$name.json"), true);
		if (!is_array($schema)) {
			throw new OpError("Schema $name is unreadable.");
		}
		return $schema;
	}

	// --- Fuseau horaire ----------------------------------------------------------

	private function timeZoneNames() {
		foreach ($this->loadSchema('generic')['settings'] as $setting) {
			if ($setting['key'] === 'time zone name') {
				return array_values(array_filter(array_column($setting['options'], 'value'), 'strlen'));
			}
		}
		return [];
	}

	public function normalizeTimeZone($value) {
		$v = trim(trim((string) $value), '"');
		if ($v === '') {
			return null;
		}
		$names = $this->timeZoneNames();
		foreach ($names as $name) {
			if (strcasecmp($name, $v) === 0) {
				return $name;
			}
		}
		// POSIX : la partie avant la première virgule identifie le fuseau
		$posix = str_replace(' ', '', explode(',', $v, 2)[0]);
		if (isset(self::POSIX_TZ[$posix])) {
			return self::POSIX_TZ[$posix];
		}
		// IANA (« Europe/Paris ») : on cherche la ville dans les codes Mitel
		if (strpos($v, '/') !== false) {
			$city = str_replace('_', ' ', substr(strrchr($v, '/'), 1));
			foreach ($names as $name) {
				if (strcasecmp(explode('-', $name, 2)[1] ?? $name, $city) === 0) {
					return $name;
				}
			}
		}
		return null;
	}

	private function checkTimeZone(array &$data) {
		$value = $data['time zone name'] ?? '';
		if ($value === '') {
			return [];
		}
		$code = $this->normalizeTimeZone($value);
		if ($code === $value) {
			return [];
		}
		if ($code !== null) {
			$data['time zone name'] = $code;
			return ["time zone name \"$value\" is not a Mitel code (ignored by firmware 6.x): converted to $code."];
		}
		return ["time zone name \"$value\" is not a Mitel code: firmware 6.x will ignore it and stay on UTC. "
			. 'Pick a value from the Time zone list.'];
	}

	// --- Fichiers .cfg -----------------------------------------------------------

	public function generateCfg(array $values, $raw, $serverIp) {
		$vals = [];
		$prepends = [];
		foreach ($values as $key => $val) {
			// Une valeur sur plusieurs lignes ajouterait des paramètres au fichier
			$val = is_scalar($val) ? str_replace(["\r", "\n"], ' ', (string) $val) : '';
			if (strpos($key, 'prepend') !== false) {
				$prepends[str_replace('prepend', 'value', $key)] = $val;
			} else {
				$vals[$key] = $val;
			}
		}

		$schemes = ['background image' => 'http', 'screen saver background image' => 'http', 'directory 1' => 'tftp'];
		$lines = ['# Provisioning Profile'];
		foreach ($vals as $key => $val) {
			if ($val === '') {
				continue;
			}
			if (($prepends[$key] ?? '') !== '') {
				$val = $prepends[$key] . $val;
			} elseif (isset($schemes[$key]) && !preg_match('#^(https?|tftp)://#', $val)) {
				$val = "{$schemes[$key]}://$serverIp/$val";
			}
			$lines[] = "$key: $val";
		}

		$customFound = false;
		foreach (explode("\n", (string) $raw) as $line) {
			$line = trim($line);
			if (strpos($line, '[CUSTOM]') !== 0) {
				continue;
			}
			if (!$customFound) {
				$lines[] = "\n# Custom / Unmapped Settings";
				$customFound = true;
			}
			$line = trim(substr($line, strlen('[CUSTOM]')));
			if ($line !== '') {
				$lines[] = $line;
			}
		}
		return implode("\n", $lines) . "\n";
	}

	/** Un « # » hors guillemets commence un commentaire (entre guillemets, c'est un dièse). */
	private static function stripComment($val) {
		$inQuotes = false;
		for ($i = 0, $n = strlen($val); $i < $n; $i++) {
			if ($val[$i] === '"') {
				$inQuotes = !$inQuotes;
			} elseif ($val[$i] === '#' && !$inQuotes) {
				return trim(substr($val, 0, $i));
			}
		}
		return trim($val);
	}

	private static function hexOnly($value) {
		return preg_replace('/[^0-9A-F]/', '', strtoupper((string) $value));
	}

	private function detectModel(array $data, $filename, array $endpoints) {
		$models = $this->listModels();
		// Le modèle déclaré dans l'inventaire (libellé du poste) prime sur la détection par clés
		$mac = substr(self::hexOnly($filename), 0, 12);
		if (strlen($mac) === 12) {
			foreach ($endpoints as $ep) {
				if (self::hexOnly($ep['mac'] ?? '') !== $mac) {
					continue;
				}
				foreach ($models as $model) {
					if (stripos($ep['label'] ?? '', rtrim($model, 'i')) !== false) {
						return $model;
					}
				}
			}
		}
		$byKey = ['6920' => '/^hardkey/', '6863i' => '/^prgkey/', '6867i' => '/^(softkey|topsoftkey|expmod)/'];
		foreach ($byKey as $model => $pattern) {
			if (preg_grep($pattern, array_keys($data))) {
				return in_array((string) $model, $models, true) ? (string) $model : null;
			}
		}
		return null;
	}

	public function parseCfg($text, $filename, array $endpoints) {
		if (!mb_check_encoding($text, 'UTF-8')) {
			$text = mb_convert_encoding($text, 'UTF-8', 'ISO-8859-1');
		}
		$data = [];
		foreach (preg_split('/\r\n|\r|\n/', $text) as $line) {
			$line = trim($line);
			if ($line === '' || $line[0] === '#' || strpos($line, ':') === false) {
				continue;
			}
			[$key, $val] = explode(':', $line, 2);
			$data[trim($key)] = self::stripComment($val);
		}
		$model = $this->detectModel($data, $filename, $endpoints);
		$warnings = $this->checkTimeZone($data);
		// (object) : un tableau vide doit rester un objet en JSON
		return ['data' => (object) $data, 'model' => $model, 'warnings' => $warnings];
	}

	// --- Dossier TFTP --------------------------------------------------------------

	public function safeFilename($name) {
		$clean = trim(basename(str_replace('\\', '/', (string) $name)));
		if (!preg_match('/^[A-Za-z0-9][A-Za-z0-9 ._-]*\.(cfg|txt)$/i', $clean)) {
			throw new OpError('Invalid filename: it must end with .cfg or .txt.');
		}
		return $clean;
	}

	public function listFiles() {
		$names = @scandir($this->tftpDir);
		if ($names === false) {
			throw new OpError("{$this->tftpDir} is missing or not readable by the web server.");
		}
		return array_values(array_filter($names, fn($n) =>
			preg_match('/\.(cfg|txt)$/i', $n) && is_file("{$this->tftpDir}/$n")));
	}

	public function readFile($name) {
		$path = $this->tftpDir . '/' . $this->safeFilename($name);
		$content = is_file($path) ? @file_get_contents($path) : false;
		if ($content === false) {
			throw new OpError("$path cannot be read.");
		}
		return $content;
	}

	/** Écrit via un fichier temporaire : un téléphone ne peut pas lire un fichier à moitié écrit. */
	private function atomicWrite($name, $content) {
		$path = "{$this->tftpDir}/$name";
		$tmp = "{$this->tftpDir}/.$name." . bin2hex(random_bytes(4)) . '.tmp';
		if (@file_put_contents($tmp, $content) !== strlen($content)) {
			@unlink($tmp);
			throw new OpError("Cannot write to {$this->tftpDir}: check its permissions and free space.");
		}
		// Le serveur TFTP lit souvent sous un autre utilisateur
		@chmod($tmp, is_file($path) ? fileperms($path) & 0777 : 0644);
		// « fwconsole reload » tourne en root : garder le propriétaire du dossier
		if (function_exists('posix_geteuid') && posix_geteuid() === 0) {
			@chown($tmp, fileowner($this->tftpDir));
			@chgrp($tmp, filegroup($this->tftpDir));
		}
		if (!@rename($tmp, $path)) {
			@unlink($tmp);
			throw new OpError("Cannot replace $path.");
		}
	}

	public function writeFile($name, $content) {
		$name = $this->safeFilename($name);
		$path = "{$this->tftpDir}/$name";
		$backup = null;
		if (is_file($path)) {
			$backup = "$name.bak";
			if (!@copy($path, "{$this->tftpDir}/$backup")) {
				throw new OpError("Cannot back up $path: nothing was changed.");
			}
		}
		$this->atomicWrite($name, $content);
		return ['filename' => $name, 'backup' => $backup];
	}

	/**
	 * Annuaire téléchargé par les téléphones (« directory 1 ») : nom, numéro, ligne.
	 * Noms réduits à l'ASCII simple, que toutes les versions de firmware savent lire.
	 */
	public static function directoryCsv(array $contacts) {
		$fp = fopen('php://temp', 'w+');
		foreach ($contacts as $contact) {
			$name = html_entity_decode((string) $contact['name'], ENT_QUOTES, 'UTF-8');
			$name = (string) @iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $name);
			$name = trim(preg_replace('/\s+/', ' ', preg_replace('/[^a-zA-Z0-9\s]/', '', $name)));
			$number = preg_replace('/[^0-9]/', '', (string) $contact['number']);
			if ($name !== '' && $number !== '') {
				fputcsv($fp, [$name, $number, '1']);
			}
		}
		rewind($fp);
		return stream_get_contents($fp);
	}

	/**
	 * Menu XML affiché par la touche « Annuaire » des téléphones, à partir du même CSV que l'annuaire
	 * copié. Les téléphones acceptent 30 lignes par écran : la suite est sur la page suivante.
	 */
	public static function directoryXml($csv, $url, $page = 1) {
		$rows = self::directoryRows($csv);
		$pages = array_chunk($rows, 28);
		$page = max(1, min((int) $page, count($pages)));
		$esc = static fn($text) => htmlspecialchars($text, ENT_XML1 | ENT_QUOTES, 'UTF-8');
		$xml = '<?xml version="1.0" encoding="UTF-8"?>' . "\n";
		if (!$rows) {
			return $xml . "<AastraIPPhoneTextScreen>\n<Title>Annuaire</Title>\n<Text>Annuaire vide</Text>\n</AastraIPPhoneTextScreen>\n";
		}
		$xml .= "<AastraIPPhoneTextMenu destroyOnExit=\"yes\">\n<Title>Annuaire</Title>\n";
		foreach ($pages[$page - 1] as [$name, $number]) {
			$xml .= "<MenuItem><Prompt>{$esc($name)}</Prompt><URI>Dial:{$esc($number)}</URI><Dial>{$esc($number)}</Dial></MenuItem>\n";
		}
		if ($page < count($pages)) {
			$xml .= "<MenuItem><Prompt>Suite...</Prompt><URI>{$esc($url . '&page=' . ($page + 1))}</URI></MenuItem>\n";
		}
		return $xml . "</AastraIPPhoneTextMenu>\n";
	}

	/** Le même annuaire pour le « Remote Phone Book » des téléphones et bases DECT Yealink. */
	public static function directoryYealinkXml($csv) {
		$xml = '<?xml version="1.0" encoding="UTF-8"?>' . "\n<YealinkIPPhoneDirectory>\n";
		foreach (self::directoryRows($csv) as [$name, $number]) {
			$name = htmlspecialchars($name, ENT_XML1 | ENT_QUOTES, 'UTF-8');
			$xml .= "<DirectoryEntry><Name>$name</Name><Telephone>$number</Telephone></DirectoryEntry>\n";
		}
		return $xml . "</YealinkIPPhoneDirectory>\n";
	}

	private static function directoryRows($csv) {
		$rows = array_map(static fn($line) => str_getcsv($line), preg_split('/\n/', trim($csv), -1, PREG_SPLIT_NO_EMPTY));
		usort($rows, static fn($a, $b) => strnatcasecmp($a[0], $b[0]));
		return $rows;
	}

	/** Vrai pour une adresse privée du réseau local (IPv4). */
	public static function isLan($ip) {
		return filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4) !== false
			&& preg_match('/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/', $ip) === 1;
	}

	/** Numéro composable depuis la France : +33 6… devient 06…, les autres pays 00… */
	public static function dialable($number) {
		$number = preg_replace('/\(0\)|[^0-9+]/', '', (string) $number);
		return preg_replace(['/^(\+|00)33/', '/^\+/'], ['0', '00'], $number);
	}

	/** Remplace l'annuaire s'il a changé. Une liste vide ne l'efface pas. */
	public function writeDirectory($csv) {
		$path = "{$this->tftpDir}/" . self::DIRECTORY_NAME;
		if ($csv === '' || @file_get_contents($path) === $csv) {
			return false;
		}
		$this->atomicWrite(self::DIRECTORY_NAME, $csv);
		return true;
	}

	public function writeWallpaper($file) {
		if (!function_exists('imagecreatefromstring')) {
			throw new OpError('The PHP GD extension is not installed on this server.');
		}
		$size = @getimagesize($file);
		if (!$size || !in_array($size[2], [IMAGETYPE_PNG, IMAGETYPE_JPEG], true)) {
			throw new OpError('The image must be a PNG or JPEG file.');
		}
		[$w, $h] = $size;
		if ($w * $h > 25000000) {
			throw new OpError('The image is too large (25 megapixels maximum).');
		}
		$src = @imagecreatefromstring((string) file_get_contents($file));
		if (!$src) {
			throw new OpError('The image could not be decoded.');
		}
		// Recadrage centré en 320x240
		$scale = min($w / 320, $h / 240);
		$cw = (int) round(320 * $scale);
		$ch = (int) round(240 * $scale);
		$dst = imagecreatetruecolor(320, 240);
		imagecopyresampled($dst, $src, 0, 0, intdiv($w - $cw, 2), intdiv($h - $ch, 2), 320, 240, $cw, $ch);
		imagetruecolortopalette($dst, true, 256);
		ob_start();
		imagepng($dst, null, 9);
		$this->atomicWrite(self::WALLPAPER_NAME, ob_get_clean());
		return self::WALLPAPER_NAME;
	}

	// --- Inventaire ------------------------------------------------------------------

	private function endpointFields(array $in) {
		$mac = self::hexOnly($in['mac'] ?? '');
		if (strlen($mac) !== 12) {
			throw new OpError('A valid MAC address is required (12 hexadecimal digits).');
		}
		$ip = trim((string) ($in['ip'] ?? ''));
		return [
			'mac' => implode(':', str_split($mac, 2)),
			'ip' => $ip === '' ? '' : $this->validateIp($ip),
			'label' => trim((string) ($in['label'] ?? '')),
		];
	}

	public function addEndpoint(array $endpoints, array $in) {
		$entry = $this->endpointFields($in);
		if (in_array($entry['mac'], array_column($endpoints, 'mac'), true)) {
			throw new OpError("{$entry['mac']} is already in the inventory: select it and use Update Selected.");
		}
		$endpoints[] = $entry;
		return $endpoints;
	}

	public function updateEndpoint(array $endpoints, $oldMac, array $in) {
		$entry = $this->endpointFields($in);
		$macs = array_column($endpoints, 'mac');
		$index = array_search($oldMac, $macs, true);
		if ($index === false) {
			throw new OpError("$oldMac is no longer in the inventory.");
		}
		if ($entry['mac'] !== $oldMac && in_array($entry['mac'], $macs, true)) {
			throw new OpError("{$entry['mac']} is already in the inventory.");
		}
		$endpoints[$index] = $entry;
		return $endpoints;
	}

	public function deleteEndpoint(array $endpoints, $mac) {
		return array_values(array_filter($endpoints, static fn($e) => $e['mac'] !== $mac));
	}

	// --- Téléphones --------------------------------------------------------------------

	private function validateIp($ip) {
		$ip = trim((string) $ip);
		if (!filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
			throw new OpError("Invalid IPv4 address: '$ip'");
		}
		return $ip;
	}

	private function reachable($ip) {
		foreach ([80, 443] as $port) {
			$sock = @fsockopen($ip, $port, $errno, $errstr, 1);
			if ($sock) {
				fclose($sock);
				return true;
			}
		}
		return false;
	}

	public function fetchMac($ip) {
		$ip = $this->validateIp($ip);
		// Une tentative de connexion suffit à remplir la table ARP du noyau, même si le port est fermé
		$this->reachable($ip);
		foreach (@file('/proc/net/arp') ?: [] as $line) {
			$cols = preg_split('/\s+/', trim($line));
			// Drapeau 0x2 : entrée confirmée ; sans lui, la MAC peut être celle d'un poste éteint
			if ($cols[0] === $ip && (hexdec($cols[2] ?? '0') & 2) && isset($cols[3])) {
				return strtoupper($cols[3]);
			}
		}
		throw new OpError("Phone at $ip did not respond or isn't on the PBX's local subnet.");
	}

	/** POST sans suivre les redirections ; renvoie [statut, Location, IP locale]. */
	private function phonePost($ip, $scheme, $path, array $fields, $password) {
		$ch = curl_init("$scheme://$ip$path");
		curl_setopt_array($ch, [
			CURLOPT_POST => true,
			CURLOPT_POSTFIELDS => http_build_query($fields),
			CURLOPT_HTTPAUTH => CURLAUTH_BASIC,
			CURLOPT_USERPWD => "admin:$password",
			CURLOPT_RETURNTRANSFER => true,
			CURLOPT_FOLLOWLOCATION => false,
			CURLOPT_PROXY => '',
			CURLOPT_CONNECTTIMEOUT => 5,
			CURLOPT_TIMEOUT => 10,
			// Les téléphones utilisent un certificat auto-signé
			CURLOPT_SSL_VERIFYPEER => false,
			CURLOPT_SSL_VERIFYHOST => 0,
		]);
		$result = curl_exec($ch);
		$errno = curl_errno($ch);
		$error = curl_error($ch);
		$sent = curl_getinfo($ch, CURLINFO_REQUEST_SIZE) > 0;
		$info = [
			curl_getinfo($ch, CURLINFO_RESPONSE_CODE),
			(string) curl_getinfo($ch, CURLINFO_REDIRECT_URL),
			(string) curl_getinfo($ch, CURLINFO_LOCAL_IP),
		];
		curl_close($ch);
		if ($result === false) {
			$dropped = [CURLE_OPERATION_TIMEOUTED, CURLE_GOT_NOTHING, CURLE_RECV_ERROR, CURLE_PARTIAL_FILE];
			if ($sent && in_array($errno, $dropped, true)) {
				throw new PhoneDropped($info[2]);
			}
			throw new \RuntimeException($error);
		}
		return $info;
	}

	private function waitOffline($ip, $seconds = self::REBOOT_CONFIRM_SECONDS) {
		$deadline = microtime(true) + $seconds;
		while (microtime(true) < $deadline) {
			if (!$this->reachable($ip)) {
				return true;
			}
			sleep(1);
		}
		return false;
	}

	/** Poste enregistré à cette adresse, d'après « pjsip show contacts ». */
	public static function asteriskEndpoint($contacts, $ip) {
		$pattern = '~^\s*Contact:\s+([\w.-]+)/sips?:(?:[^@\s]*@)?' . preg_quote($ip, '~') . '[:;\s]~m';
		return preg_match($pattern, $contacts, $m) ? $m[1] : null;
	}

	/**
	 * Redémarre un poste et vérifie qu'il passe réellement hors ligne.
	 * 1. NOTIFY « check-sync » envoyé par Asterisk ($notify) : le téléphone relit ses fichiers, sans
	 *    mot de passe web, et ne redémarre que s'ils ont changé.
	 * 2. Page « Reset » de l'interface web du téléphone.
	 * 3. Push XML « Command: Reset », accepté seulement si l'IP du PBX figure dans
	 *    « xml application post list ».
	 */
	public function reboot($ip, $password, ?callable $notify = null) {
		$ip = $this->validateIp($ip);
		if (!$this->reachable($ip)) {
			throw new OpError("$ip is unreachable from the PBX (ports 80/443). Check the IP and the network route.");
		}
		$methods = [
			['web UI reset', '/reset.html', ['resetOption' => '0']],
			['XML push', '/', ['xml' => self::REBOOT_XML]],
		];
		$attempts = [];
		$localIp = '';
		$unchanged = null;
		if ($notify) {
			try {
				$endpoint = $notify($ip);
				if ($this->waitOffline($ip, self::NOTIFY_CONFIRM_SECONDS)) {
					return "$ip is restarting (confirmed, extension $endpoint notified by the PBX).";
				}
				// Le téléphone a relu ses fichiers : il ne redémarre que s'ils ont changé
				$unchanged = "$ip was told by the PBX to reload its files, but it did not restart: nothing new to apply, "
					. "or it is in a call. To force a restart, enter the phone's web password.";
				if ($password === '') {
					return $unchanged;
				}
				$attempts[] = "PBX notify: sent to extension $endpoint but the phone stayed online";
			} catch (OpError $e) {
				$attempts[] = "PBX notify: {$e->getMessage()}";
			}
		}
		foreach ($methods as [$name, $path, $fields]) {
			foreach (['http', 'https'] as $scheme) {
				try {
					[$status, $location, $localIp] = $this->phonePost($ip, $scheme, $path, $fields, $password);
				} catch (PhoneDropped $e) {
					[$status, $location, $localIp] = ['dropped', '', $e->getMessage()];
				} catch (\RuntimeException $e) {
					$attempts[] = "$name $scheme: {$e->getMessage()}";
					continue;
				}
				if ($status === 401) {
					if ($unchanged !== null) {
						return "$unchanged The one given was rejected.";
					}
					throw new OpError("$ip rejected the admin password (HTTP 401). Check the Phone Web Password."
						. implode('', array_map(static fn($a) => " $a.", $attempts)));
				}
				if ($status !== 'dropped' && $status >= 300 && $status < 400) {
					$attempts[] = "$name $scheme: redirected to " . ($location ?: '?');
					continue;
				}
				if ($status !== 'dropped' && $status >= 400) {
					$attempts[] = "$name $scheme: HTTP $status";
					break;
				}
				if ($this->waitOffline($ip)) {
					return "$ip is restarting (confirmed, via $name over " . strtoupper($scheme) . ').';
				}
				$attempts[] = "$name $scheme: accepted (HTTP $status) but the phone stayed online";
				break;
			}
		}
		$hint = $localIp !== ''
			? " For the XML method, $localIp must be in the phone's \"xml application post list\"." : '';
		throw new OpError("$ip did not restart. " . implode('; ', $attempts) . ".$hint");
	}
}
