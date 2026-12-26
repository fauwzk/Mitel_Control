package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"time"
)

func premier(chemins ...string) string {
	for _, c := range chemins {
		if filepath.IsAbs(c) {
			if _, err := os.Stat(c); err == nil {
				return c
			}
		} else if p, err := exec.LookPath(c); err == nil && c != "" {
			return p
		}
	}
	return ""
}

func dansProgrammes(suite string) (l []string) {
	for _, v := range []string{"ProgramFiles", "ProgramFiles(x86)", "LocalAppData"} {
		if d := os.Getenv(v); d != "" {
			l = append(l, filepath.Join(d, suite))
		}
	}
	return
}

func chromium() string {
	switch runtime.GOOS {
	case "windows":
		return premier(append(dansProgrammes(`Google\Chrome\Application\chrome.exe`), dansProgrammes(`Microsoft\Edge\Application\msedge.exe`)...)...)
	case "darwin":
		return premier("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
			"/Applications/Chromium.app/Contents/MacOS/Chromium", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
	}
	return premier("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")
}

func firefox() string {
	switch runtime.GOOS {
	case "windows":
		return premier(dansProgrammes(`Mozilla Firefox\firefox.exe`)...)
	case "darwin":
		return premier("/Applications/Firefox.app/Contents/MacOS/firefox")
	}
	return premier("firefox", "firefox-esr")
}

// Pas de trafic de fond ni de DNS chiffré, qui contourneraient ou rempliraient le modem
const prefsFirefox = `user_pref("network.trr.mode", 5);
user_pref("network.captive-portal-service.enabled", false);
user_pref("network.connectivity-service.enabled", false);
user_pref("media.peerconnection.enabled", false);
user_pref("dom.security.https_first", false);
user_pref("dom.security.https_first_schemeless", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.enabled", false);
user_pref("app.normandy.enabled", false);
user_pref("extensions.update.enabled", false);
user_pref("browser.safebrowsing.downloads.remote.enabled", false);
user_pref("browser.safebrowsing.malware.enabled", false);
user_pref("browser.safebrowsing.phishing.enabled", false);
user_pref("browser.newtabpage.enabled", false);
user_pref("browser.startup.page", 0);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("services.settings.server", "http://127.0.0.1:9/");
`

func lancer(prog string, args ...string) (*exec.Cmd, error) {
	c := exec.Command(prog, args...)
	if err := c.Start(); err != nil {
		return nil, err
	}
	return c, nil
}

// Le premier processus lancé est le navigateur ; les suivants lui passent la page et se terminent.
type navigateur struct {
	sync.Mutex
	proc *exec.Cmd
	fini chan struct{}
}

var navigation, reglages navigateur

// suivre renvoie un canal fermé à la fin du navigateur.
func (n *navigateur) suivre(c *exec.Cmd) <-chan struct{} {
	n.Lock()
	defer n.Unlock()
	if n.proc != nil {
		go c.Wait()
		return n.fini
	}
	fini := make(chan struct{})
	n.proc, n.fini = c, fini
	go func() {
		c.Wait()
		n.Lock()
		n.proc = nil
		n.Unlock()
		close(fini)
	}()
	return fini
}

// Resté ouvert, il garderait l'ancien port au prochain lancement.
func (n *navigateur) fermer() {
	n.Lock()
	c, fini := n.proc, n.fini
	n.Unlock()
	if c != nil {
		arreter(c)
		select {
		case <-fini:
		case <-time.After(4 * time.Second):
		}
	}
}

// Navigateur séparé, dont tout le trafic passe par le proxy du modem.
func ouvrirNavigation(port int, page string) error {
	if n := chromium(); n != "" {
		c, err := lancer(n, "--user-data-dir="+filepath.Join(dossier(), "navigation"), fmt.Sprintf("--proxy-server=http://127.0.0.1:%d", port),
			"--proxy-bypass-list=<-loopback>", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--no-first-run", "--no-default-browser-check",
			"--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-extensions",
			"--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable,OptimizationHints,MediaRouter", "--new-window", page)
		if err == nil {
			navigation.suivre(c)
		}
		return err
	}
	if n := firefox(); n != "" {
		d := filepath.Join(dossier(), "navigation-firefox")
		os.MkdirAll(d, 0o700)
		prefs := fmt.Sprintf(`user_pref("network.proxy.type", 1);
user_pref("network.proxy.http", "127.0.0.1");
user_pref("network.proxy.http_port", %[1]d);
user_pref("network.proxy.ssl", "127.0.0.1");
user_pref("network.proxy.ssl_port", %[1]d);
user_pref("network.proxy.no_proxies_on", "");
user_pref("network.proxy.allow_hijacking_localhost", true);
user_pref("network.proxy.failover_direct", false);
`, port) + prefsFirefox
		if err := os.WriteFile(filepath.Join(d, "user.js"), []byte(prefs), 0o600); err != nil {
			return err
		}
		c, err := lancer(n, "-profile", d, page)
		if err == nil {
			navigation.suivre(c)
		}
		return err
	}
	return errors.New("aucun navigateur compatible (Chrome, Edge, Chromium, Brave ou Firefox)")
}

// Ouvre la page de réglages dans une fenêtre à part, dont la fermeture est signalée par le canal.
// Sans navigateur connu, celui du système.
func ouvrirFenetre(url string) <-chan struct{} {
	if n := chromium(); n != "" {
		if c, err := lancer(n, "--app="+url, "--user-data-dir="+filepath.Join(dossier(), "fenetre"), "--window-size=460,760",
			"--no-proxy-server", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-background-networking"); err == nil {
			return reglages.suivre(c)
		}
	}
	if n := firefox(); n != "" {
		d := filepath.Join(dossier(), "fenetre-firefox")
		os.MkdirAll(d, 0o700)
		os.WriteFile(filepath.Join(d, "user.js"), []byte(prefsFirefox+`user_pref("network.proxy.type", 0);
`), 0o600)
		if c, err := lancer(n, "-profile", d, "-width", "480", "-height", "860", url); err == nil {
			return reglages.suivre(c)
		}
	}
	var c *exec.Cmd
	var err error
	switch runtime.GOOS {
	case "windows":
		c, err = lancer("rundll32", "url.dll,FileProtocolHandler", url)
	case "darwin":
		c, err = lancer("open", url)
	default:
		c, err = lancer("xdg-open", url)
	}
	if err == nil {
		go c.Wait()
	} else {
		fmt.Fprintln(os.Stderr, "Ouvrir cette adresse dans un navigateur :", url)
	}
	return nil
}
