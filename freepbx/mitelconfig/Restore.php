<?php
namespace FreePBX\modules\Mitelconfig;

use FreePBX\modules\Backup as Base;

class Restore extends Base\RestoreBase {
	public function runRestore() {
		$settings = $this->getConfigs();
		foreach ($settings['kvstore'] ?? [] as $id => $values) {
			$this->FreePBX->Mitelconfig->setMultiConfig($values, $id);
		}
	}
}
