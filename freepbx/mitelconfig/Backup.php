<?php
namespace FreePBX\modules\Mitelconfig;

use FreePBX\modules\Backup as Base;

class Backup extends Base\BackupBase {
	public function runBackup($id, $transaction) {
		$this->addConfigs(['kvstore' => $this->dumpKVStore()]);
	}
}
