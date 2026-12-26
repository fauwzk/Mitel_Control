// Icône de la barre des menus du Mac, sans rien compiler : osascript -l JavaScript icone.js <fichier d'état>
// Le client écrit son état dans le fichier ; chaque choix part sur la sortie standard, une ligne par action.
ObjC.import("AppKit");
function run(argv) {
  const app = $.NSApplication.sharedApplication, sortie = $.NSFileHandle.fileHandleWithStandardOutput;
  app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
  const dire = t => sortie.writeData($(t + "\n").dataUsingEncoding($.NSUTF8StringEncoding));
  const objet = $.NSStatusBar.systemStatusBar.statusItemWithLength($.NSVariableStatusItemLength);
  const menu = $.NSMenu.alloc.init, actions = [];
  menu.autoenablesItems = false;
  let maj = () => {};
  ObjC.registerSubclass({name: "FetsModem", methods: {
    "choisir:": {types: ["void", ["id"]], implementation: i => dire(actions[i.tag])},
    "actualiser:": {types: ["void", ["id"]], implementation: () => maj()}}});
  const cible = $.FetsModem.alloc.init;
  const ligne = (m, titre, action) => {
    const i = $.NSMenuItem.alloc.initWithTitleActionKeyEquivalent(titre, action ? "choisir:" : null, "");
    if (action) { i.target = cible; i.tag = actions.push(action) - 1; } else i.enabled = false;
    m.addItem(i);
    return i;
  };
  const infos = [0, 1, 2, 3].map(() => ligne(menu, "", null));
  menu.addItem($.NSMenuItem.separatorItem);
  const appels = [["1001", "Internet"], ["1002", "Web d'autrefois"], ["1003", "Internet et maison"]].map(n => ligne(menu, "Appeler " + n.join(", "), "appeler " + n[0]));
  const page = ligne(menu, "Ouvrir le navigateur du modem", "page"), fin = ligne(menu, "Raccrocher", "raccrocher");
  menu.addItem($.NSMenuItem.separatorItem);
  const sous = $.NSMenu.alloc.init, vitesse = ligne(menu, "Vitesse maximale", null);
  sous.autoenablesItems = false; vitesse.enabled = true; vitesse.submenu = sous;
  const choix = ["56000", "33600", "28800", "14400", "9600", "2400", "1200", "300"].map(v => [v, ligne(sous, v + " bit/s", "vitesse " + v)]);
  ligne(menu, "Réglages…", "reglages");
  ligne(menu, "Quitter", "quitter");
  objet.menu = menu;
  maj = () => {
    dire(""); // si le client a disparu, cette écriture nous arrête aussi
    const t = $.NSString.stringWithContentsOfFileEncodingError(argv[0], $.NSUTF8StringEncoding, null);
    let m;
    try { m = JSON.parse(t.js); } catch (e) { return; }
    const libre = m.Etat == "libre" || m.Etat == "echec";
    objet.button.title = {libre: "☎︎", echec: "☎︎ ✕", raccroche: "☎︎ …"}[m.Etat] || "☎︎ " + m.Titre + (m.Etat == "appel" ? "…" : "");
    infos.forEach((i, k) => { i.title = m.Lignes[k] || ""; i.hidden = !m.Lignes[k]; });
    appels.forEach(i => i.enabled = libre);
    page.enabled = m.Etat == "connecte";
    fin.enabled = !libre && m.Etat != "raccroche";
    choix.forEach(([v, i]) => i.state = v == m.Vitesse ? 1 : 0);
  };
  maj();
  const minuterie = $.NSTimer.timerWithTimeIntervalTargetSelectorUserInfoRepeats(1, cible, "actualiser:", null, true);
  $.NSRunLoop.currentRunLoop.addTimerForMode(minuterie, $.NSRunLoopCommonModes);
  app.run;
}
