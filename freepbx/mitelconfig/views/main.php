<?php if (!defined('FREEPBX_IS_AUTH')) { die('No direct script access allowed'); } ?>
<link rel="stylesheet" href="modules/mitelconfig/assets/ui/module.css?v=<?= (int) $version ?>">
<div class="container-fluid" id="mitelconfig-app">
	<h1>Mitel Config Manager</h1>
	<div class="row">
		<div class="col-lg-8">
			<div class="fpbx-container"><div class="display full-border mc-box">
				<div class="mc-toolbar">
					<label for="file-select">File</label>
					<select id="file-select" class="form-control"><option value="">— open a file —</option></select>
					<label for="model-select">Phone type</label>
					<select id="model-select" class="form-control"><option value="">— generic only —</option></select>
					<span class="mc-spacer"></span>
					<button type="button" class="btn btn-default" id="new-config"><i class="fa fa-file-o"></i> New</button>
					<label class="btn btn-default"><i class="fa fa-upload"></i> Import
						<input type="file" id="load-file" accept=".cfg,.txt" hidden>
					</label>
					<button type="button" class="btn btn-default" id="save-file"><i class="fa fa-download"></i> Download</button>
				</div>
				<div class="mc-toolbar">
					<label for="current-file">Save as</label>
					<input type="text" id="current-file" class="form-control" placeholder="MAC address">
					<button type="button" class="btn btn-default" id="format-mac">Format MAC</button>
					<button type="button" class="btn btn-primary" id="write-file"><i class="fa fa-save"></i> Save</button>
					<span class="mc-spacer"></span>
					<input type="search" id="field-filter" class="form-control" placeholder="Search settings" aria-label="Search settings">
				</div>
				<p class="hint" id="model-description"></p>

				<ul class="nav nav-tabs" role="tablist">
					<li><a role="tab" tabindex="0" data-tab="generic" class="active">Global Settings <span class="badge" id="badge-generic"></span></a></li>
					<li><a role="tab" tabindex="0" data-tab="lines">Lines <span class="badge" id="badge-lines"></span></a></li>
					<li><a role="tab" tabindex="0" data-tab="keys">Keys <span class="badge" id="badge-keys"></span></a></li>
					<li><a role="tab" tabindex="0" data-tab="model">Model Options <span class="badge" id="badge-model"></span></a></li>
					<li><a role="tab" tabindex="0" data-tab="raw">Custom Settings</a></li>
				</ul>
				<div class="display">
					<div class="tab-panel" data-panel="generic"><div id="generic-fields"></div></div>
					<div class="tab-panel" data-panel="lines" hidden>
						<div class="chips" id="line-chips"></div>
						<div class="mc-toolbar">
							<label for="extension-select">Extension</label>
							<select id="extension-select" class="form-control"><option value="">— select —</option></select>
							<button type="button" class="btn btn-default" id="fill-line">Fill Line 1</button>
						</div>
						<div id="line-fields"></div>
					</div>
					<div class="tab-panel" data-panel="keys" hidden>
						<div class="chips" id="key-group-chips"></div>
						<p class="hint" id="key-group-hint"></p>
						<div class="table-responsive"><table class="table table-striped keys-table" id="keys-table"></table></div>
						<p class="hint" id="keys-empty">Select a phone type to configure its keys.</p>
					</div>
					<div class="tab-panel" data-panel="model" hidden>
						<div id="model-fields"></div>
						<p class="hint" id="model-empty">No model-specific options for this phone type.</p>
					</div>
					<div class="tab-panel" data-panel="raw" hidden>
						<p class="hint">Settings that have no field in the other tabs.</p>
						<textarea id="raw-editor" class="form-control" spellcheck="false" aria-label="Custom settings"></textarea>
					</div>
				</div>
			</div></div>
		</div>

		<div class="col-lg-4">
			<div class="fpbx-container"><div class="display full-border mc-box">
				<h3>Phones</h3>
				<p class="hint">Click a phone to open its configuration file.</p>
				<ul class="listbox" id="inventory"></ul>
				<div class="mc-form">
					<label for="inv-ip">IP address</label>
					<div class="mc-inline">
						<input type="text" id="inv-ip" class="form-control">
						<button type="button" class="btn btn-default" id="fetch-mac">Find MAC</button>
					</div>
					<label for="inv-mac">MAC address</label>
					<input type="text" id="inv-mac" class="form-control">
					<label for="inv-label">Label</label>
					<input type="text" id="inv-label" class="form-control" placeholder="6920 Bureau">
				</div>
				<div class="mc-toolbar">
					<button type="button" class="btn btn-default" id="add-endpoint"><i class="fa fa-plus"></i> Add</button>
					<button type="button" class="btn btn-default" id="update-endpoint"><i class="fa fa-pencil"></i> Update Selected</button>
					<button type="button" class="btn btn-default" id="delete-endpoint"><i class="fa fa-trash"></i> Delete Selected</button>
				</div>
			</div></div>

			<div class="fpbx-container"><div class="display full-border mc-box">
				<h3>Reboot</h3>
				<div class="mc-form">
					<label for="phone-pass">Phone admin password</label>
					<div class="mc-inline">
						<input type="password" id="phone-pass" class="form-control" value="22222" autocomplete="off">
						<button type="button" class="btn btn-default" id="reboot-phone"><i class="fa fa-refresh"></i> Reboot Selected</button>
					</div>
				</div>
			</div></div>

			<div class="fpbx-container"><div class="display full-border mc-box">
				<h3>Wallpaper</h3>
				<p class="hint">Resized to 320x240 and saved as fond_leger.png.</p>
				<label class="btn btn-default"><i class="fa fa-picture-o"></i> Choose an image
					<input type="file" id="wallpaper-file" accept=".png,.jpg,.jpeg" hidden>
				</label>
			</div></div>
		</div>
	</div>
	<div class="statusbar" id="status" role="status" aria-live="polite">Loading…</div>
</div>
<script src="modules/mitelconfig/assets/ui/app.js?v=<?= (int) $version ?>"></script>
