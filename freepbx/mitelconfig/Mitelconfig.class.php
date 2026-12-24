<?php
namespace FreePBX\modules;

require_once __DIR__ . '/lib/MitelCore.php';

use Mitelconfig\MitelCore;
use Mitelconfig\OpError;

/**
 * Module FreePBX : relie l'interface à MitelCore (fichiers .cfg, téléphones), à l'inventaire
 * (stockage clé/valeur du module) et aux extensions du PBX.
 */
class Mitelconfig extends \FreePBX_Helpers implements \BMO {
	private const TFTP_DIR = '/tftpboot';
	private const PHONEBOOK = 'phonebook';
	private const COMMANDS = [
		'schemas', 'schema', 'generate', 'parse', 'files', 'read', 'write', 'wallpaper',
		'endpoints', 'addendpoint', 'updateendpoint', 'deleteendpoint',
		'extensions', 'extension', 'fetchmac', 'reboot',
	];

	private $freepbx;
	private $db;

	public function __construct($freepbx = null) {
		if ($freepbx === null) {
			throw new \Exception('Not given a FreePBX Object');
		}
		parent::__construct($freepbx);
		$this->freepbx = $freepbx;
		$this->db = $freepbx->Database;
	}

	public function install() {
		$this->freepbx->Job->addClass('mitelconfig', 'directory', 'FreePBX\modules\Mitelconfig\Job', '*/10 * * * *');
	}
	public function uninstall() {
		$this->freepbx->Job->remove('mitelconfig', 'directory');
		$this->deleteAll();
	}
	public function backup() {}
	public function restore($backup) {}
	public function doConfigPageInit($page) {}

	public function showPage() {
		$version = @filemtime(__DIR__ . '/assets/ui/app.js') ?: 1;
		ob_start();
		include __DIR__ . '/views/main.php';
		return ob_get_clean();
	}

	// --- Annuaire des téléphones : extensions et contacts externes partagés -----------

	/** Appelé à chaque « Apply Config ». */
	public function genConfig() {
		return ['directory' => $this->directory()];
	}

	public function writeConfig($conf) {
		try {
			(new MitelCore(self::TFTP_DIR, __DIR__ . '/schemas'))->writeDirectory($conf['directory'] ?? '');
		} catch (OpError $e) {
			// L'annuaire ne doit jamais empêcher FreePBX d'appliquer sa configuration
			dbug('mitelconfig: ' . $e->getMessage());
		}
	}

	public function refreshDirectory() {
		$this->writeConfig($this->genConfig());
	}

	private function directory() {
		$sql = "SELECT name, extension AS number FROM users WHERE extension REGEXP '^[0-9]+$' ORDER BY name";
		$contacts = $this->db->query($sql)->fetchAll(\PDO::FETCH_ASSOC);
		return MitelCore::directoryCsv(array_merge($contacts, $this->externalContacts()));
	}

	/**
	 * Contacts des groupes externes de Contact Manager visibles par tous (owner = -1). Le réglage
	 * « directory_prefix » du module est le préfixe à composer pour sortir (ex. : 9).
	 */
	private function externalContacts() {
		if (!$this->freepbx->Modules->checkStatus('contactmanager')) {
			return [];
		}
		$prefix = (string) $this->getConfig('directory_prefix');
		$sql = "SELECT e.id, e.displayname, e.fname, e.lname, e.company, n.number, n.type
			FROM contactmanager_groups g
			JOIN contactmanager_group_entries e ON e.groupid = g.id
			JOIN contactmanager_entry_numbers n ON n.entryid = e.id
			WHERE g.type = 'external' AND g.owner = -1 AND n.number <> ''
			ORDER BY e.displayname, e.id, n.id";
		$rows = $this->db->query($sql)->fetchAll(\PDO::FETCH_ASSOC);
		$perContact = array_count_values(array_column($rows, 'id'));
		$contacts = [];
		foreach ($rows as $row) {
			$name = $row['displayname'] ?: (trim("{$row['fname']} {$row['lname']}") ?: $row['company']);
			$contacts[] = [
				'name' => $perContact[$row['id']] > 1 ? "$name {$row['type']}" : $name,
				'number' => $prefix . MitelCore::dialable($row['number']),
			];
		}
		return $contacts;
	}

	// --- Ajax ----------------------------------------------------------------

	public function ajaxRequest($command, &$setting) {
		if ($command === self::PHONEBOOK) {
			// Lu par les téléphones, sans session FreePBX : l'accès est limité au réseau local
			$setting['authenticate'] = false;
			$setting['allowremote'] = true;
			return MitelCore::isLan($_SERVER['REMOTE_ADDR'] ?? '') && !isset($_SERVER['HTTP_X_FORWARDED_FOR']);
		}
		return in_array($command, self::COMMANDS, true);
	}

	/** Annuaire en direct : les téléphones attendent du XML, pas la réponse JSON de FreePBX. */
	public function ajaxCustomHandler() {
		if (($_REQUEST['command'] ?? '') !== self::PHONEBOOK) {
			return false;
		}
		$url = "http://{$_SERVER['SERVER_ADDR']}/admin/ajax.php?module=mitelconfig&command=" . self::PHONEBOOK;
		$page = is_scalar($_GET['page'] ?? null) ? (int) $_GET['page'] : 1;
		$xml = ($_GET['format'] ?? '') === 'yealink'
			? MitelCore::directoryYealinkXml($this->directory())
			: MitelCore::directoryXml($this->directory(), $url, $page);
		header_remove();
		header('Content-Type: text/xml; charset=UTF-8');
		header('Content-Length: ' . strlen($xml));
		header('Cache-Control: no-store');
		echo $xml;
		return true;
	}

	public function ajaxHandler() {
		try {
			// En-tête impossible à envoyer depuis un autre site sans accord CORS (anti-CSRF)
			if (($_SERVER['HTTP_X_REQUESTED_WITH'] ?? '') !== 'XMLHttpRequest') {
				throw new OpError('Invalid request.');
			}
			$command = $_REQUEST['command'] ?? '';
			if (!in_array($command, self::COMMANDS, true)) {
				throw new OpError('Unknown command.');
			}
			$body = json_decode((string) file_get_contents('php://input'), true);
			return ['status' => true] + $this->dispatch($command, is_array($body) ? $body : []);
		} catch (OpError $e) {
			return ['status' => false, 'message' => $e->getMessage()];
		} catch (\Throwable $e) {
			dbug('mitelconfig: ' . $e->getMessage());
			return ['status' => false, 'message' => 'Internal error: ' . $e->getMessage()];
		}
	}

	private function dispatch($command, array $in) {
		$core = new MitelCore(self::TFTP_DIR, __DIR__ . '/schemas');
		$str = static fn($key) => is_scalar($in[$key] ?? null) ? (string) $in[$key] : '';

		switch ($command) {
			case 'schemas':
				return ['generic' => $core->loadSchema('generic'), 'models' => $core->listModels()];
			case 'schema':
				return ['schema' => $core->loadSchema($str('name'))];
			case 'generate':
				return ['content' => $core->generateCfg((array) ($in['values'] ?? []), $str('raw'), $this->pbxAddress())];
			case 'parse':
				$name = $core->safeFilename($str('name'));
				return ['filename' => $name] + $core->parseCfg($str('content'), $name, $this->endpoints());
			case 'files':
				return ['files' => $core->listFiles()];
			case 'read':
				$name = $core->safeFilename($str('name'));
				return ['filename' => $name] + $core->parseCfg($core->readFile($name), $name, $this->endpoints());
			case 'write':
				$content = $core->generateCfg((array) ($in['values'] ?? []), $str('raw'), $this->pbxAddress());
				return $core->writeFile($str('filename'), $content);
			case 'wallpaper':
				$upload = $_FILES['file'] ?? null;
				if (!$upload || $upload['error'] !== UPLOAD_ERR_OK || !is_uploaded_file($upload['tmp_name'])) {
					throw new OpError('No image received (or larger than the PHP upload limit).');
				}
				return ['filename' => $core->writeWallpaper($upload['tmp_name'])];

			case 'endpoints':
				return ['endpoints' => $this->endpoints()];
			case 'addendpoint':
				return $this->saveEndpoints($core->addEndpoint($this->endpoints(), $in));
			case 'updateendpoint':
				return $this->saveEndpoints($core->updateEndpoint($this->endpoints(), $str('old_mac'), $in));
			case 'deleteendpoint':
				return $this->saveEndpoints($core->deleteEndpoint($this->endpoints(), $str('mac')));

			case 'extensions':
				return ['extensions' => $this->extensions()];
			case 'extension':
				return ['extension' => $this->extension($str('extension'))];

			case 'fetchmac':
				return ['mac' => $core->fetchMac($str('ip'))];
			case 'reboot':
				set_time_limit(120);
				return ['message' => $core->reboot($str('ip'), $str('password'), [$this, 'notifyPhone'])];
		}
		throw new OpError('Unknown command.');
	}

	/** Envoie le NOTIFY « check-sync » au poste enregistré à cette adresse, et renvoie son numéro. */
	public function notifyPhone($ip) {
		$astman = $this->FreePBX->astman;
		if (!$astman || !$astman->connected()) {
			throw new OpError('Asterisk is not reachable');
		}
		$endpoint = MitelCore::asteriskEndpoint($astman->Command('pjsip show contacts')['data'] ?? '', $ip);
		if ($endpoint === null) {
			throw new OpError('no extension is registered from this address');
		}
		$output = $astman->Command("pjsip send notify aastra-check-cfg endpoint $endpoint")['data'] ?? '';
		if (strpos($output, 'Sending NOTIFY') === false) {
			throw new OpError(trim($output) ?: 'refused by Asterisk');
		}
		return $endpoint;
	}

	/**
	 * Adresse du PBX sur le réseau, telle que les téléphones la voient : celle de l'interface qui
	 * porte la route par défaut. SERVER_ADDR dépend du chemin pris par le navigateur (VPN, proxy).
	 */
	private function pbxAddress() {
		// Un socket UDP « connecté » choisit la route sans rien envoyer
		$sock = @stream_socket_client('udp://192.0.2.1:9');
		$name = $sock ? (string) stream_socket_get_name($sock, false) : '';
		$ip = substr($name, 0, (int) strrpos($name, ':'));
		return $ip !== '' ? $ip : ($_SERVER['SERVER_ADDR'] ?? '');
	}

	// --- Inventaire ------------------------------------------------------------

	private function endpoints() {
		$endpoints = $this->getConfig('endpoints');
		return is_array($endpoints) ? array_values($endpoints) : [];
	}

	private function saveEndpoints(array $endpoints) {
		$this->setConfig('endpoints', $endpoints);
		return ['endpoints' => $endpoints];
	}

	// --- Extensions du PBX -------------------------------------------------------

	private function extensions() {
		$sql = "SELECT id, description, tech FROM devices WHERE tech IN ('pjsip', 'sip') ORDER BY LENGTH(id), id";
		return $this->db->query($sql)->fetchAll(\PDO::FETCH_ASSOC);
	}

	private function extension($id) {
		$sth = $this->db->prepare("SELECT id, description, tech FROM devices WHERE id = ? AND tech IN ('pjsip', 'sip')");
		$sth->execute([$id]);
		$device = $sth->fetch(\PDO::FETCH_ASSOC);
		if (!$device) {
			throw new OpError("Extension $id does not exist.");
		}
		$sth = $this->db->prepare("SELECT data FROM sip WHERE id = ? AND keyword = 'secret'");
		$sth->execute([$id]);
		$secret = $sth->fetchColumn();
		if ($secret === false || $secret === '') {
			throw new OpError("Extension $id has no SIP secret.");
		}
		return [
			'id' => $device['id'],
			'name' => $device['description'] ?: $device['id'],
			'secret' => $secret,
			'address' => $this->pbxAddress(),
			'port' => $this->sipPort($device['tech']),
		];
	}

	/** Port UDP du driver SIP, ou null s'il n'est pas connu (l'interface le signale). */
	private function sipPort($tech) {
		try {
			$port = $this->freepbx->Sipsettings->getDriverPort($tech, 'udp');
			return $port ? (int) $port : null;
		} catch (\Throwable $e) {
			return null;
		}
	}
}
