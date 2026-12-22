<?php
// Vérifie que le module FreePBX (PHP) donne les mêmes résultats que la version Docker (compat.json).
require __DIR__ . '/../freepbx/mitelconfig/lib/MitelCore.php';
$core = new Mitelconfig\MitelCore(sys_get_temp_dir(), __DIR__ . '/../freepbx/mitelconfig/schemas');
$cases = json_decode(file_get_contents(__DIR__ . '/compat.json'), true);
$errors = 0;
$check = function ($expected, $actual) use (&$errors) {
	if ($expected !== $actual) {
		$errors++;
		fwrite(STDERR, "Différence :\n  attendu " . json_encode($expected) . "\n  obtenu  " . json_encode($actual) . "\n");
	}
};
foreach ($cases['parse'] as $c) {
	$r = $core->parseCfg($c['text'], $c['name'], []);
	$check([$c['data'], $c['model'], $c['warnings']], [(array) $r['data'], $r['model'], count($r['warnings'])]);
}
foreach ($cases['generate'] as $c) {
	$check($c['text'], $core->generateCfg($c['values'], $c['raw'], $c['host']));
}
echo $errors ? "Compatibilité : $errors erreur(s)\n" : "Compatibilité : OK (PHP)\n";
exit($errors ? 1 : 0);
