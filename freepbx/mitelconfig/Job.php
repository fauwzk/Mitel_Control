<?php
namespace FreePBX\modules\Mitelconfig;

use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\OutputInterface;

/** Contact Manager n'exige pas d'« Apply Config » : l'annuaire est donc aussi vérifié régulièrement. */
class Job implements \FreePBX\Job\TaskInterface {
	public static function run(InputInterface $input, OutputInterface $output) {
		\FreePBX::Mitelconfig()->refreshDirectory();
		return true;
	}
}
