// Interface commune à la version Docker et au module FreePBX.
// La source est static/app.js ; freepbx/build.py la copie dans le module.
(() => {
"use strict";

// Dans FreePBX, l'interface vit dans #mitelconfig-app ; en version autonome, elle occupe toute la page
const root = document.getElementById("mitelconfig-app") || document;
const inFreepbx = root !== document;
const $ = (sel) => root.querySelector(sel);

// Attache un gestionnaire si l'élément existe dans cette version de l'interface
function on(sel, event, handler) {
    const el = $(sel);
    if (el) el.addEventListener(event, handler);
}

const state = {
    generic: { settings: [] },
    models: [],
    modelSchema: null,
    values: {},          // valeurs courantes, indexées par clé de config
    dirty: false,        // réglages modifiés depuis l'ouverture ou l'enregistrement
    files: [],           // fichiers présents sur le serveur
    fileSelected: null,
    openedFile: null,    // fichier du serveur dont viennent les réglages affichés
    inventory: [],
    inventorySelected: null,
};

const PERSISTED_INPUTS = ["ftp-host", "ftp-user", "ftp-path"];

// --- Utilitaires -------------------------------------------------------------

function setStatus(message, kind = "info") {
    const el = $("#status");
    el.textContent = message;
    el.className = `statusbar ${kind}`;
}

async function request(path, { json, form, method, headers = {} } = {}) {
    const opts = { method: method || (json || form ? "POST" : "GET"), headers: { ...headers } };
    if (json !== undefined) {
        opts.headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(json);
    } else if (form) {
        opts.body = form;
    }
    const res = await fetch(path, opts);
    if (res.status === 401) {
        if (!inFreepbx) location.href = "/login";
        throw new Error("Session expired: reload the page and log in again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.status === false) throw new Error(data.message || data.error || `HTTP ${res.status}`);
    return data;
}

function fileForm(file, fields = {}) {
    const form = new FormData();
    for (const [k, v] of Object.entries(fields)) form.append(k, v);
    form.append("file", file);
    return form;
}

// Exécute une action en désactivant le bouton et en affichant les erreurs dans la barre d'état
async function run(button, busyMessage, fn) {
    if (button) button.disabled = true;
    if (busyMessage) setStatus(busyMessage, "busy");
    try {
        await fn();
    } catch (e) {
        setStatus(e.message, "error");
    } finally {
        if (button) button.disabled = false;
    }
}

function storageGet(key) {
    try { return localStorage.getItem(key); } catch { return null; }
}
function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch { /* stockage indisponible */ }
}

// --- Serveurs : mêmes fonctions pour Flask (Docker) et pour FreePBX --------------

function sftpCreds() {
    return {
        host: $("#ftp-host").value.trim(),
        user: $("#ftp-user").value,
        password: $("#ftp-pass").value,
        path: $("#ftp-path").value.trim(),
    };
}

const dockerServer = {
    schemas: () => request("/api/schemas"),
    schema: (name) => request(`/api/schemas/${encodeURIComponent(name)}`),
    generate: (config) => request("/api/config/generate", { json: { ...config, server_ip: sftpCreds().host } }),
    parse: (file) => request("/api/config/parse", { form: fileForm(file) }),
    files: () => request("/api/sftp/list", { json: sftpCreds() }),
    read: (name) => request("/api/sftp/download", { json: { ...sftpCreds(), name } }),
    write: (filename, config) => request("/api/sftp/upload", { json: { ...sftpCreds(), ...config, filename } }),
    wallpaper: (file) => request("/api/sftp/wallpaper", { form: fileForm(file, sftpCreds()) }),
    endpoints: () => request("/api/endpoints"),
    addEndpoint: (ep) => request("/api/endpoints", { json: ep }),
    updateEndpoint: (mac, ep) => request(`/api/endpoints/${encodeURIComponent(mac)}`, { method: "PUT", json: ep }),
    deleteEndpoint: (mac) => request(`/api/endpoints/${encodeURIComponent(mac)}`, { method: "DELETE" }),
    fetchMac: (ip) => request("/api/phone/fetch-mac", { json: { ip } }),
    // Avec la connexion SFTP, le FreePBX prévient lui-même le téléphone
    reboot: (ip, password) => request("/api/phone/reboot", { json: { ip, password, sftp: sftpCreds() } }),
};

function freepbx(command, options = { json: {} }) {
    return request(`ajax.php?module=mitelconfig&command=${command}`,
        { ...options, headers: { "X-Requested-With": "XMLHttpRequest" } });
}

const freepbxServer = {
    schemas: () => freepbx("schemas"),
    schema: async (name) => (await freepbx("schema", { json: { name } })).schema,
    generate: (config) => freepbx("generate", { json: config }),
    parse: async (file) => freepbx("parse", { json: { name: file.name, content: await file.text() } }),
    files: () => freepbx("files"),
    read: (name) => freepbx("read", { json: { name } }),
    write: (filename, config) => freepbx("write", { json: { ...config, filename } }),
    wallpaper: (file) => freepbx("wallpaper", { form: fileForm(file) }),
    endpoints: () => freepbx("endpoints"),
    addEndpoint: (ep) => freepbx("addendpoint", { json: ep }),
    updateEndpoint: (mac, ep) => freepbx("updateendpoint", { json: { ...ep, old_mac: mac } }),
    deleteEndpoint: (mac) => freepbx("deleteendpoint", { json: { mac } }),
    fetchMac: (ip) => freepbx("fetchmac", { json: { ip } }),
    reboot: (ip, password) => freepbx("reboot", { json: { ip, password } }),
    extensions: () => freepbx("extensions"),
    extension: (id) => freepbx("extension", { json: { extension: id } }),
};

const server = inFreepbx ? freepbxServer : dockerServer;

// --- Schémas et clés ---------------------------------------------------------

const MAX_LINES = 24;
const KEY_FIELD_LABELS = { type: "Type", label: "Label", value: "Value", line: "Line", states: "States", locked: "Locked" };

function lineCount() {
    return state.modelSchema && state.modelSchema.lines ? state.modelSchema.lines : MAX_LINES;
}

function keyGroups() {
    return state.modelSchema && state.modelSchema.key_groups ? state.modelSchema.key_groups : [];
}

function groupKey(group, n, field) {
    return `${group.pattern.replace("{n}", n)} ${field}`;
}

function lineKey(setting, n) {
    return setting.key.replace("{n}", n);
}

// Liste ordonnée de toutes les clés gérées par l'interface pour le modèle courant
function allKeys() {
    const keys = [];
    for (const s of state.generic.settings) keys.push(s.key);
    for (const s of (state.modelSchema ? state.modelSchema.settings || [] : [])) keys.push(s.key);
    for (let n = 1; n <= lineCount(); n++) {
        for (const s of state.generic.line_settings || []) keys.push(lineKey(s, n));
    }
    for (const g of keyGroups()) {
        for (let n = 1; n <= g.count; n++) for (const f of g.fields) keys.push(groupKey(g, n, f));
    }
    return keys;
}

function collectValues() {
    const values = {};
    for (const k of allKeys()) {
        const v = state.values[k];
        if (v !== undefined && v !== "") values[k] = v;
    }
    return values;
}

const isSet = (key) => state.values[key] !== undefined && state.values[key] !== "";

// --- Champs ------------------------------------------------------------------

function normalizeOptions(options) {
    return (options || []).map((o) => (typeof o === "object" ? o : { value: o, label: o === "" ? "(empty)" : o }));
}

let datalistSeq = 0;
const datalists = new Map();

function datalistFor(values) {
    const id = values.join("\u0001");
    if (!datalists.has(id)) {
        const dl = document.createElement("datalist");
        dl.id = `dl-${++datalistSeq}`;
        for (const v of values) dl.append(new Option(v, v));
        document.body.append(dl);
        datalists.set(id, dl.id);
    }
    return datalists.get(id);
}

function makeSelect(options, value, onChange) {
    const select = document.createElement("select");
    select.className = "form-control";
    const opts = normalizeOptions(options);
    if (value !== "" && !opts.some((o) => String(o.value) === value)) {
        opts.push({ value, label: `${value} (custom)` });
    }
    for (const o of opts) select.append(new Option(o.label, o.value));
    select.value = value;
    select.addEventListener("change", () => onChange(select.value));
    return select;
}

function makeInput(type, value, onChange, { suggestions, placeholder } = {}) {
    const input = document.createElement("input");
    input.className = "form-control";
    input.type = type === "password" ? "password" : "text";
    input.autocomplete = type === "password" ? "new-password" : "off";
    input.value = value;
    if (placeholder) input.placeholder = placeholder;
    if (suggestions && suggestions.length) input.setAttribute("list", datalistFor(suggestions));
    input.addEventListener("input", () => onChange(input.value));
    return input;
}

function setValue(key, value) {
    state.values[key] = value;
    state.dirty = true;
    scheduleBadges();
}

function fieldControl(setting, key) {
    let value = state.values[key] ?? "";
    if (setting.type === "choice") {
        const opts = normalizeOptions(setting.options);
        // Anciens schémas sans option vide : la première option sert de valeur par défaut
        if (value === "" && opts.length && !opts.some((o) => o.value === "")) {
            value = String(opts[0].value);
            state.values[key] = value;
        }
        return makeSelect(setting.options, value, (v) => setValue(key, v));
    }
    return makeInput(setting.type, value, (v) => setValue(key, v), { suggestions: setting.suggestions });
}

function renderField(setting, key) {
    const field = document.createElement("label");
    field.className = "field element-container";
    field.dataset.search = `${setting.label} ${key}`.toLowerCase();
    field.dataset.key = key;

    const title = document.createElement("span");
    title.textContent = setting.label;
    const meta = document.createElement("small");
    const parts = [key];
    if (setting.default !== undefined) parts.push(`default ${setting.default}`);
    meta.textContent = parts.join(" · ");
    field.append(title, meta, fieldControl(setting, key));
    if (setting.help) {
        const help = document.createElement("em");
        help.textContent = setting.help;
        field.append(help);
    }
    return field;
}

// Regroupe les paramètres par section dans des blocs repliables
function renderSections(settings, container, keyOf = (s) => s.key) {
    container.replaceChildren();
    const bySection = new Map();
    for (const s of settings) {
        const name = s.section || "Settings";
        if (!bySection.has(name)) bySection.set(name, []);
        bySection.get(name).push(s);
    }
    for (const [name, list] of bySection) {
        const details = document.createElement("details");
        details.className = "section";
        const openKey = `mitel.section.${container.id}.${name}`;
        details.open = storageGet(openKey) !== "0";
        details.addEventListener("toggle", () => storageSet(openKey, details.open ? "1" : "0"));
        const summary = document.createElement("summary");
        const title = document.createElement("span");
        title.textContent = name;
        const badge = document.createElement("span");
        badge.className = "badge";
        summary.append(title, badge);
        const grid = document.createElement("div");
        grid.className = "fields";
        for (const s of list) grid.append(renderField(s, keyOf(s)));
        details.append(summary, grid);
        container.append(details);
    }
}

// --- Onglet Lignes -----------------------------------------------------------

let currentLine = 1;

function renderLines() {
    if (currentLine > lineCount()) currentLine = 1;
    const chips = $("#line-chips");
    chips.replaceChildren();
    for (let n = 1; n <= lineCount(); n++) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn btn-default btn-sm";
        b.textContent = `Line ${n}`;
        b.dataset.line = n;
        b.classList.toggle("active", n === currentLine);
        b.addEventListener("click", () => { currentLine = n; renderLines(); applyFilter(); });
        chips.append(b);
    }
    if (inFreepbx) $("#fill-line").textContent = `Fill Line ${currentLine}`;
    renderSections(state.generic.line_settings || [], $("#line-fields"), (s) => lineKey(s, currentLine));
    updateBadges();
}

// --- Onglet Touches ----------------------------------------------------------

let currentGroup = null;

function rowConfigured(group, n) {
    return group.fields.some((f) => isSet(groupKey(group, n, f)));
}

function renderKeys() {
    const groups = keyGroups();
    $("#keys-empty").hidden = groups.length > 0;
    if (!groups.some((g) => g.id === currentGroup)) currentGroup = groups.length ? groups[0].id : null;

    const chips = $("#key-group-chips");
    chips.replaceChildren();
    for (const g of groups) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn btn-default btn-sm";
        b.textContent = g.label;
        b.dataset.group = g.id;
        b.classList.toggle("active", g.id === currentGroup);
        b.addEventListener("click", () => { currentGroup = g.id; renderKeys(); });
        chips.append(b);
    }

    const table = $("#keys-table");
    table.replaceChildren();
    const group = groups.find((g) => g.id === currentGroup);
    $("#key-group-hint").textContent = group
        ? `${group.count} keys · parameters "${group.pattern.replace("{n}", "N")} ${group.fields.join(" / ")}"`
        : "";
    if (!group) return;

    const head = table.createTHead().insertRow();
    head.insertCell().textContent = "Key";
    for (const f of group.fields) head.insertCell().textContent = KEY_FIELD_LABELS[f] || f;
    const body = table.createTBody();
    const lineOptions = [{ value: "", label: "—" }, ...Array.from({ length: lineCount() }, (_, i) => String(i + 1))];

    for (let n = 1; n <= group.count; n++) {
        const row = body.insertRow();
        const name = group.names && group.names[n] ? `${n} · ${group.names[n]}` : String(n);
        row.insertCell().textContent = name;
        for (const f of group.fields) {
            const key = groupKey(group, n, f);
            const value = state.values[key] ?? "";
            const onChange = (v) => { setValue(key, v); row.classList.toggle("configured", rowConfigured(group, n)); };
            let control;
            if (f === "type") {
                control = makeSelect([{ value: "", label: "—" }, ...(group.types || [])], value, onChange);
            } else if (f === "line") {
                control = makeSelect(lineOptions, value, onChange);
            } else if (f === "locked") {
                control = makeSelect([{ value: "", label: "—" }, { value: "0", label: "No" }, { value: "1", label: "Yes" }],
                    value, onChange);
            } else {
                control = makeInput("string", value, onChange,
                    f === "states" ? { placeholder: "idle connected incoming outgoing busy" } : {});
            }
            control.title = key;
            control.setAttribute("aria-label", `Key ${name} ${f}`);
            const cell = row.insertCell();
            cell.className = `col-${f}`;
            cell.append(control);
        }
        row.classList.toggle("configured", rowConfigured(group, n));
    }
    updateBadges();
}

// --- Compteurs de paramètres renseignés ---------------------------------------

let badgeTimer = null;
function scheduleBadges() {
    clearTimeout(badgeTimer);
    badgeTimer = setTimeout(updateBadges, 150);
}

function setBadge(el, count) {
    if (el) el.textContent = count ? String(count) : "";
}

function updateBadges() {
    const countSettings = (settings) => settings.filter((s) => isSet(s.key)).length;
    setBadge($("#badge-generic"), countSettings(state.generic.settings));
    setBadge($("#badge-model"), countSettings(state.modelSchema ? state.modelSchema.settings || [] : []));

    let lines = 0;
    for (let n = 1; n <= lineCount(); n++) {
        const used = (state.generic.line_settings || []).some((s) => isSet(lineKey(s, n)));
        if (used) lines++;
        const chip = root.querySelector(`#line-chips [data-line="${n}"]`);
        if (chip) chip.classList.toggle("has-data", used);
    }
    setBadge($("#badge-lines"), lines);

    let keys = 0;
    for (const g of keyGroups()) {
        let used = 0;
        for (let n = 1; n <= g.count; n++) if (rowConfigured(g, n)) used++;
        keys += used;
        const chip = root.querySelector(`#key-group-chips [data-group="${g.id}"]`);
        if (chip) chip.dataset.count = used || "";
    }
    setBadge($("#badge-keys"), keys);

    root.querySelectorAll("details.section").forEach((d) => {
        const n = [...d.querySelectorAll(".field")].filter((f) => isSet(f.dataset.key)).length;
        setBadge(d.querySelector("summary .badge"), n);
    });
}

// --- Construction du formulaire ------------------------------------------------

function buildForm() {
    renderSections(state.generic.settings, $("#generic-fields"));
    const modelSettings = state.modelSchema ? state.modelSchema.settings || [] : [];
    renderSections(modelSettings, $("#model-fields"));
    $("#model-empty").hidden = modelSettings.length > 0;
    $("#model-description").textContent = state.modelSchema ? state.modelSchema.description || "" : "";
    renderLines();
    renderKeys();
    applyFilter();
}

function buildRawEditor(loaded) {
    const keys = new Set(allKeys());
    const mapped = [];
    const unmapped = [];
    for (const [k, v] of Object.entries(loaded)) {
        if (keys.has(k)) mapped.push(`${k}: ${v}`);
        else unmapped.push(`[CUSTOM] ${k}: ${v}`);
    }
    let text = "# --- STANDARD SETTINGS (Edit these via the UI Tabs) ---\n";
    text += "# Note: Edits to standard settings in this box are ignored on save.\n";
    if (mapped.length) text += mapped.join("\n") + "\n";
    text += "\n# --- CUSTOM SETTINGS (Editable) ---\n";
    text += "# Note: Keep the [CUSTOM] tag so the app knows to save these.\n";
    text += unmapped.length ? unmapped.join("\n") + "\n" : "# Example: [CUSTOM] new_variable: value\n";
    $("#raw-editor").value = text;
}

function applyFilter() {
    const q = $("#field-filter").value.trim().toLowerCase();
    root.querySelectorAll(".field").forEach((f) => {
        f.hidden = Boolean(q) && !f.dataset.search.includes(q);
    });
    root.querySelectorAll("details.section").forEach((d) => {
        const visible = [...d.querySelectorAll(".field")].some((f) => !f.hidden);
        d.hidden = Boolean(q) && !visible;
        if (q && visible) d.open = true;
    });
}

async function selectModel(name) {
    $("#model-select").value = name || "";
    state.modelSchema = name ? await server.schema(name) : null;
    buildForm();
}

async function loadSchemas(data) {
    const res = data || await server.schemas();
    state.generic = res.generic;
    state.models = res.models;
    const select = $("#model-select");
    const previous = select.value;
    select.replaceChildren(new Option("— generic only —", ""));
    for (const m of state.models) select.append(new Option(m, m));
    await selectModel(state.models.includes(previous) ? previous : "");
    if (res.auth) $("#logout-form").hidden = false;
}

// Applique un fichier .cfg analysé par le serveur (local ou SFTP)
async function applyParsedConfig(res, origin) {
    state.values = { ...res.data };
    state.dirty = false;
    state.openedFile = null;
    await selectModel(res.model || $("#model-select").value);
    buildRawEditor(res.data);
    $("#current-file").value = res.filename;
    setStatus(res.model
        ? `Loaded ${res.filename} from ${origin}. Detected model: ${res.model}`
        : `Loaded ${res.filename} from ${origin} (model not detected, keeping current selection)`, "ok");
    if (res.warnings && res.warnings.length) setStatus(res.warnings.join(" "), "error");
}

function configPayload() {
    return { values: collectValues(), raw: $("#raw-editor").value };
}

// Modèle déduit du libellé d'un poste de l'inventaire (ex. « 6920i » → 6920)
function modelFromLabel(label) {
    const l = (label || "").toLowerCase();
    return state.models.find((m) => l.includes(m.toLowerCase().replace(/i$/, ""))) || null;
}

// --- Studio ------------------------------------------------------------------

function initStudio() {
    $("#model-select").addEventListener("change", (e) =>
        run(null, null, () => selectModel(e.target.value)));

    on("#refresh-schemas", "click", (e) => run(e.currentTarget, "Reloading schemas…", async () => {
        await loadSchemas();
        setStatus("JSON schemas reloaded successfully.", "ok");
    }));

    on("#regen-models", "click", (e) => {
        if (!confirm("Delete and regenerate all JSON phone models from the built-in defaults?")) return;
        run(e.currentTarget, "Regenerating models…", async () => {
            await loadSchemas(await request("/api/schemas/regenerate", { json: {} }));
            setStatus("JSON models regenerated.", "ok");
        });
    });

    $("#new-config").addEventListener("click", () => {
        if (!confirm("Clear every setting of the current configuration?")) return;
        state.values = {};
        state.dirty = false;
        state.openedFile = null;
        buildForm();
        buildRawEditor({});
        setStatus("New empty configuration.", "ok");
    });

    $("#format-mac").addEventListener("click", () => {
        const clean = $("#current-file").value.replace(/[^a-fA-F0-9]/g, "").toUpperCase();
        if (clean.length >= 12) {
            const filename = `${clean.slice(0, 12)}.cfg`;
            $("#current-file").value = filename;
            setStatus(`Formatted filename: ${filename}`, "ok");
        } else {
            setStatus("Please enter a valid MAC address.", "error");
        }
    });

    $("#load-file").addEventListener("change", (e) => {
        const file = e.target.files[0];
        if (!file) return;
        run(null, `Parsing ${file.name}…`, async () => {
            await applyParsedConfig(await server.parse(file), "local file");
        }).finally(() => { e.target.value = ""; });
    });

    $("#save-file").addEventListener("click", (e) => run(e.currentTarget, null, async () => {
        const { content } = await server.generate(configPayload());
        const name = $("#current-file").value.trim() || "macaddress.cfg";
        const url = URL.createObjectURL(new Blob([content], { type: "text/plain" }));
        const a = Object.assign(document.createElement("a"), { href: url, download: name });
        document.body.append(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        setStatus(`Saved ${name} locally.`, "ok");
    }));

    $("#write-file").addEventListener("click", (e) => {
        const filename = $("#current-file").value.trim();
        if (state.files.includes(filename) && filename !== state.openedFile
            && !confirm(`${filename} already exists and is not the file you opened.\nReplace it with the settings shown here?`)) return;
        run(e.currentTarget, `Saving ${filename}…`, async () => {
            const res = await server.write(filename, configPayload());
            state.openedFile = res.filename;
            state.dirty = false;
            if (state.files.length || inFreepbx) await loadFiles();
            setStatus(`${res.filename} saved on the server${res.backup ? ` (previous version kept as ${res.backup})` : ""}. `
                + "Reboot the phone to apply it.", "ok");
        });
    });

    $("#field-filter").addEventListener("input", applyFilter);

    const tabs = root.querySelectorAll("[data-tab]");
    const showTab = (name) => {
        tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
        root.querySelectorAll(".tab-panel").forEach((p) => { p.hidden = p.dataset.panel !== name; });
        storageSet("mitel.tab", name);
    };
    tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
    const savedTab = storageGet("mitel.tab");
    if (savedTab && root.querySelector(`[data-tab="${savedTab}"]`)) showTab(savedTab);

    buildRawEditor({});
}

// --- Fichiers du serveur (dossier TFTP du FreePBX, ou SFTP en version Docker) ------

async function openFile(name) {
    await applyParsedConfig(await server.read(name), "the server");
    state.openedFile = name;
    if (inFreepbx) $("#file-select").value = name;
}

function confirmDiscard() {
    return !state.dirty || confirm("Discard the changes you have not saved?");
}

async function loadFiles() {
    state.files = (await server.files()).files;
    if (inFreepbx) {
        $("#file-select").replaceChildren(new Option("— open a file —", ""), ...state.files.map((f) => new Option(f, f)));
        $("#file-select").value = state.openedFile || "";
        return;
    }
    const list = $("#ftp-files");
    list.replaceChildren();
    state.fileSelected = null;
    if (!state.files.length) {
        list.innerHTML = '<li class="placeholder">No .cfg / .txt files found.</li>';
        return;
    }
    for (const name of state.files) {
        const li = document.createElement("li");
        li.textContent = name;
        li.addEventListener("click", () => {
            list.querySelectorAll("li").forEach((x) => x.classList.remove("selected"));
            li.classList.add("selected");
            state.fileSelected = name;
        });
        li.addEventListener("dblclick", () => $("#ftp-download").click());
        list.append(li);
    }
}

function initFiles() {
    on("#file-select", "change", (e) => {
        const name = e.target.value;
        if (!name || !confirmDiscard()) {
            e.target.value = state.openedFile || "";
            return;
        }
        run(null, `Opening ${name}…`, () => openFile(name));
    });

    if (!inFreepbx) {
        for (const id of PERSISTED_INPUTS) {
            const saved = storageGet(`mitel.${id}`);
            if (saved !== null) $(`#${id}`).value = saved;
            $(`#${id}`).addEventListener("change", (e) => storageSet(`mitel.${id}`, e.target.value));
        }
    }

    on("#ftp-list", "click", (e) => run(e.currentTarget, "Connecting to SFTP…", async () => {
        await loadFiles();
        setStatus(`Indexed SFTP active configs in ${sftpCreds().path}`, "ok");
    }));

    on("#ftp-download", "click", (e) => {
        if (!state.fileSelected) {
            setStatus("Select a file in the SFTP list first.", "error");
            return;
        }
        run(e.currentTarget, `Downloading ${state.fileSelected}…`, () => openFile(state.fileSelected));
    });

    $("#wallpaper-file").addEventListener("change", (e) => {
        const file = e.target.files[0];
        if (!file) return;
        run(null, `Optimizing and uploading ${file.name}…`, async () => {
            const res = await server.wallpaper(file);
            setStatus(`Wallpaper optimized and saved as ${res.filename}.`, "ok");
        }).finally(() => { e.target.value = ""; });
    });
}

// --- Extensions du PBX (module FreePBX uniquement) ---------------------------------

async function loadExtensions() {
    const { extensions } = await server.extensions();
    $("#extension-select").replaceChildren(new Option("— select —", ""),
        ...extensions.map((x) => new Option(`${x.id} — ${x.description}`, x.id)));
}

function initExtensions() {
    on("#fill-line", "click", (e) => {
        const id = $("#extension-select").value;
        if (!id) {
            setStatus("Select a PBX extension first.", "error");
            return;
        }
        const n = currentLine;
        run(e.currentTarget, null, async () => {
            const { extension: x } = await server.extension(id);
            // 5060 est le port par défaut des téléphones : on ne l'écrit que s'il est différent
            const port = x.port && x.port !== 5060 ? String(x.port) : "";
            Object.assign(state.values, {
                [`sip line${n} screen name`]: x.name,
                [`sip line${n} user name`]: x.id,
                [`sip line${n} display name`]: x.name,
                [`sip line${n} auth name`]: x.id,
                [`sip line${n} password`]: x.secret,
                [`sip line${n} proxy ip`]: x.address,
                [`sip line${n} proxy port`]: port,
                [`sip line${n} registrar ip`]: x.address,
                [`sip line${n} registrar port`]: port,
            });
            state.dirty = true;
            renderLines();
            applyFilter();
            if (x.port) setStatus(`Line ${n} filled from extension ${x.id} (${x.name}) on ${x.address}, SIP port ${x.port}.`, "ok");
            else setStatus(`Line ${n} filled from extension ${x.id}, but its SIP port is unknown: check the port fields.`, "error");
        });
    });
}

// --- Inventaire --------------------------------------------------------------

function renderInventory(endpoints, keepSelectedMac = null) {
    state.inventory = endpoints;
    state.inventorySelected = null;
    $("#update-endpoint").disabled = true;
    const list = $("#inventory");
    list.replaceChildren();
    if (!endpoints.length) {
        list.innerHTML = '<li class="placeholder">No endpoints added yet.</li>';
        return;
    }
    for (const ep of endpoints) {
        const li = document.createElement("li");
        li.textContent = `[${ep.mac}] ${ep.ip} - ${ep.label}`;
        li.addEventListener("click", () => {
            list.querySelectorAll("li").forEach((x) => x.classList.remove("selected"));
            li.classList.add("selected");
            state.inventorySelected = ep;
            $("#update-endpoint").disabled = false;
            // Remplit le formulaire pour pouvoir corriger l'IP, la MAC ou le libellé
            $("#inv-ip").value = ep.ip;
            $("#inv-mac").value = ep.mac;
            $("#inv-label").value = ep.label;
            const filename = `${ep.mac.replace(/:/g, "").toUpperCase()}.cfg`;
            // Dans FreePBX, choisir un poste ouvre directement son fichier
            if (inFreepbx && state.files.includes(filename)) {
                if (filename !== state.openedFile && confirmDiscard()) {
                    run(null, `Opening ${filename}…`, () => openFile(filename));
                }
                return;
            }
            $("#current-file").value = filename;
            const model = modelFromLabel(ep.label);
            if (model && model !== $("#model-select").value) {
                run(null, null, async () => {
                    await selectModel(model);
                    setStatus(`Target file set to: ${filename} (model ${model})`, "ok");
                });
            } else {
                setStatus(`Target file set to: ${filename}`, "ok");
            }
        });
        list.append(li);
        // Après une modification, le poste reste sélectionné (sans recharger le modèle)
        if (ep.mac === keepSelectedMac) {
            li.classList.add("selected");
            state.inventorySelected = ep;
            $("#update-endpoint").disabled = false;
        }
    }
}

function initInventory() {
    $("#fetch-mac").addEventListener("click", (e) => {
        const ip = $("#inv-ip").value.trim();
        if (!ip) {
            setStatus("Enter an IP address first to fetch the MAC.", "error");
            return;
        }
        run(e.currentTarget, `Looking up ${ip}…`, async () => {
            const { mac } = await server.fetchMac(ip);
            $("#inv-mac").value = mac;
            setStatus(`Success! Discovered MAC: ${mac}`, "ok");
        });
    });

    $("#add-endpoint").addEventListener("click", (e) => run(e.currentTarget, null, async () => {
        const { endpoints } = await server.addEndpoint({
            mac: $("#inv-mac").value, ip: $("#inv-ip").value, label: $("#inv-label").value,
        });
        renderInventory(endpoints);
        $("#inv-mac").value = "";
        $("#inv-ip").value = "";
        $("#inv-label").value = "";
        setStatus("Endpoint added to inventory.", "ok");
    }));

    $("#update-endpoint").addEventListener("click", (e) => {
        const ep = state.inventorySelected;
        if (!ep) {
            setStatus("Select a phone in the inventory first.", "error");
            return;
        }
        run(e.currentTarget, null, async () => {
            const mac = $("#inv-mac").value.trim().toUpperCase();
            const ip = $("#inv-ip").value.trim();
            const { endpoints } = await server.updateEndpoint(ep.mac, { mac, ip, label: $("#inv-label").value });
            renderInventory(endpoints, mac);
            setStatus(`Endpoint ${mac} updated (IP ${ip || "none"}).`, "ok");
        });
    });

    $("#delete-endpoint").addEventListener("click", (e) => {
        const ep = state.inventorySelected;
        if (!ep) return;
        run(e.currentTarget, null, async () => {
            const { endpoints } = await server.deleteEndpoint(ep.mac);
            renderInventory(endpoints);
            setStatus("Endpoint removed from inventory.", "ok");
        });
    });

    $("#reboot-phone").addEventListener("click", (e) => {
        const ep = state.inventorySelected;
        if (!ep) {
            setStatus("Please select a phone from the inventory to reboot.", "error");
            return;
        }
        run(e.currentTarget, `Rebooting ${ep.ip}, this can take up to a minute…`, async () => {
            const { message } = await server.reboot(ep.ip, $("#phone-pass").value);
            setStatus(message, "ok");
        });
    });
}

// --- Démarrage ---------------------------------------------------------------

function start() {
    initStudio();
    initFiles();
    initExtensions();
    initInventory();
    run(null, "Loading…", async () => {
        await loadSchemas();
        renderInventory((await server.endpoints()).endpoints);
        if (inFreepbx) {
            await loadExtensions();
            await loadFiles();
        }
        setStatus("Ready");
    });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
})();
