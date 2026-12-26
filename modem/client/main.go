// Client du serveur modem de Fets : appelle 1001, 1002 ou 1003 et y fait passer un navigateur séparé.
package main

import (
	"context"
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

//go:embed page.html
var page string

type Client struct {
	mu       sync.Mutex
	cfg      Config
	etat     string // libre, appel, connecte, raccroche
	detail   string
	num      numero
	connect  string
	debut    time.Time
	ppp      *PPP
	stop     context.CancelFunc
	fini     chan struct{}
	proxy    Proxy
	port     int
	vu       time.Time
	journal  io.Writer
	sansPage bool
	echec    bool // le dernier appel a échoué
	mesures  []mesure
}

func (c *Client) mettre(etat, detail string) {
	c.mu.Lock()
	c.etat, c.detail = etat, detail
	c.mu.Unlock()
	fmt.Fprintln(c.journal, time.Now().Format("15:04:05"), "==", etat, detail)
}

func (c *Client) Appeler(n string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.etat != "libre" {
		return errors.New("un appel est déjà en cours")
	}
	if err := c.cfg.verifier(); err != nil {
		return err
	}
	for _, x := range numeros {
		if x.Numero == n {
			mdp := c.cfg.InternetMdp
			if x.Utilisateur == "local" {
				mdp = c.cfg.LocalMdp
			}
			if mdp == "" {
				return fmt.Errorf("mot de passe « %s » manquant dans les réglages", x.Utilisateur)
			}
			var ctx context.Context
			ctx, c.stop = context.WithCancel(context.Background())
			c.num, c.connect, c.ppp, c.etat, c.detail, c.fini = x, "", nil, "appel", "Appel du "+n+"…", make(chan struct{})
			go c.appel(ctx, c.cfg, x, mdp)
			return nil
		}
	}
	return errors.New("numéro inconnu")
}

func (c *Client) appel(ctx context.Context, cfg Config, n numero, mdp string) {
	err := c.derouler(ctx, cfg, n, mdp)
	c.proxy.reseau.Store(nil)
	fin, echec := "Raccroché.", false
	if err != nil && ctx.Err() == nil {
		fin, echec = strings.ToUpper(err.Error()[:1])+err.Error()[1:]+".", true
	}
	c.mu.Lock()
	c.ppp, c.echec = nil, echec
	c.stop()
	c.mu.Unlock()
	c.mettre("libre", fin)
	close(c.fini)
}

func (c *Client) derouler(ctx context.Context, cfg Config, n numero, mdp string) error {
	m, err := demarrerModem(ctx, cfg, c.journal)
	if err != nil {
		return err
	}
	fermer := m.demarrerLignes()
	defer func() {
		c.mettre("raccroche", "Raccrochage…")
		m.Raccrocher()
		fermer()
	}()
	l, err := m.Composer(ctx, n.Numero, cfg.Vitesse, cfg.Son)
	if err != nil {
		return err
	}
	c.mu.Lock()
	c.connect = l
	c.mu.Unlock()
	c.mettre("appel", "Ouverture de la session…")
	p := nouveauPPP(m.Flux(), n.Utilisateur, mdp, cfg.Vitesse == "300" || cfg.Vitesse == "1200")
	fin := make(chan error, 1)
	go func() { fin <- p.Lancer(ctx) }()
	select {
	case err := <-fin:
		return err
	case <-p.Pret:
	}
	r, err := nouveauReseau(p)
	if err != nil {
		return err
	}
	defer r.Fermer()
	c.proxy.reseau.Store(r)
	c.mu.Lock()
	c.ppp, c.debut = p, time.Now()
	c.mu.Unlock()
	c.mettre("connecte", "Connecté au "+n.Numero+".")
	if !c.sansPage {
		if err := ouvrirNavigation(c.port, n.Page); err != nil {
			c.mettre("connecte", "Connecté, mais "+err.Error()+".")
		}
	}
	return <-fin
}

func (c *Client) Raccrocher() {
	c.mu.Lock()
	fini, stop := c.fini, c.stop
	libre := c.etat == "libre"
	c.mu.Unlock()
	if libre || stop == nil {
		return
	}
	stop()
	select {
	case <-fini:
	case <-time.After(12 * time.Second):
	}
}

func (c *Client) resume() map[string]any {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.vu = time.Now()
	s := map[string]any{"etat": c.etat, "detail": c.detail, "numero": c.num.Numero, "nom": c.num.Nom, "connect": strings.TrimPrefix(c.connect, "CONNECT "),
		"pret": c.cfg.verifier() == nil && c.cfg.InternetMdp != "", "port": c.port}
	if c.ppp != nil {
		s["recu"], s["emis"], s["duree"] = c.ppp.Recu.Load(), c.ppp.Emis.Load(), int(time.Since(c.debut).Seconds())
	}
	return s
}

func (c *Client) interfaceWeb(l net.Listener, jeton string, ouvrir, quitter func()) {
	repondre := func(w http.ResponseWriter, v any, err error) {
		w.Header().Set("Content-Type", "application/json")
		if err != nil {
			w.WriteHeader(http.StatusBadRequest)
			v = map[string]string{"erreur": err.Error()}
		}
		json.NewEncoder(w).Encode(v)
	}
	routes := map[string]http.HandlerFunc{}
	route := func(methode, chemin string, f http.HandlerFunc) { routes[methode+" "+chemin] = f }
	route("GET", "/", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
		io.WriteString(w, page)
	})
	route("GET", "/etat", func(w http.ResponseWriter, _ *http.Request) { repondre(w, c.resume(), nil) })
	route("GET", "/reglages", func(w http.ResponseWriter, _ *http.Request) {
		c.mu.Lock()
		s := c.cfg
		c.mu.Unlock()
		// La page sait seulement si un mot de passe existe
		repondre(w, map[string]any{"Serveur": s.Serveur, "Poste": s.Poste, "Vitesse": s.Vitesse, "Son": s.Son, "SonPossible": sonPossible, "Version": version,
			"PosteMdp": s.PosteMdp != "", "InternetMdp": s.InternetMdp != "", "LocalMdp": s.LocalMdp != ""}, nil)
	})
	route("POST", "/reglages", func(w http.ResponseWriter, q *http.Request) {
		c.mu.Lock()
		defer c.mu.Unlock()
		n := c.cfg
		n.PosteMdp, n.InternetMdp, n.LocalMdp = "", "", ""
		err := json.NewDecoder(http.MaxBytesReader(w, q.Body, 4096)).Decode(&n)
		n.Son = n.Son && sonPossible
		for _, x := range []struct{ neuf, vieux *string }{{&n.PosteMdp, &c.cfg.PosteMdp}, {&n.InternetMdp, &c.cfg.InternetMdp}, {&n.LocalMdp, &c.cfg.LocalMdp}} {
			if *x.neuf == "" { // champ laissé vide : inchangé
				*x.neuf = *x.vieux
			}
		}
		if err == nil {
			err = n.ecrire()
		}
		if err == nil {
			c.cfg = n
		}
		repondre(w, map[string]bool{"ok": true}, err)
	})
	route("POST", "/appeler/", func(w http.ResponseWriter, q *http.Request) {
		repondre(w, map[string]bool{"ok": true}, c.Appeler(strings.TrimPrefix(q.URL.Path, "/appeler/")))
	})
	route("POST", "/raccrocher", func(w http.ResponseWriter, _ *http.Request) {
		go c.Raccrocher()
		repondre(w, map[string]bool{"ok": true}, nil)
	})
	route("POST", "/page", func(w http.ResponseWriter, _ *http.Request) {
		c.mu.Lock()
		p, ok := c.num.Page, c.etat == "connecte"
		c.mu.Unlock()
		err := errors.New("le modem n'est pas connecté")
		if ok {
			err = ouvrirNavigation(c.port, p)
		}
		repondre(w, map[string]bool{"ok": true}, err)
	})
	route("POST", "/fenetre", func(w http.ResponseWriter, _ *http.Request) {
		repondre(w, map[string]bool{"ok": true}, nil)
		go ouvrir()
	})
	route("POST", "/quitter", func(w http.ResponseWriter, _ *http.Request) {
		repondre(w, map[string]bool{"ok": true}, nil)
		quitter()
	})
	hote := l.Addr().String()
	http.Serve(l, http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		// Seule notre page connaît le jeton ; l'hôte est vérifié contre les sites malveillants
		donne := q.Header.Get("X-Jeton")
		if q.URL.Path == "/" {
			donne = q.URL.Query().Get("jeton")
		}
		if q.Host != hote || donne != jeton {
			http.Error(w, "Accès refusé", http.StatusForbidden)
			return
		}
		chemin := q.URL.Path
		if strings.HasPrefix(chemin, "/appeler/") {
			chemin = "/appeler/"
		}
		if f := routes[q.Method+" "+chemin]; f != nil {
			f(w, q)
		} else {
			http.NotFound(w, q)
		}
	}))
}

func main() {
	appel := flag.String("appel", "", "appelle ce numéro sans ouvrir de fenêtre ; Ctrl+C raccroche")
	port := flag.Int("proxy", 0, "port du proxy local (libre par défaut)")
	sansFenetre := flag.Bool("sans-fenetre", false, "affiche l'adresse de la page de commande au lieu de l'ouvrir")
	flag.Parse()
	var journal io.Writer = os.Stdout
	if *appel == "" {
		f, err := os.OpenFile(filepath.Join(dossier(), "journal.txt"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600)
		if err == nil {
			defer f.Close()
			journal = f
		}
	}
	c := &Client{cfg: lireConfig(), etat: "libre", detail: "Prêt.", journal: journal, sansPage: *appel != "", vu: time.Now()}
	fmt.Fprintln(journal, "fets-modem version", version)
	l, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", *port))
	if err != nil {
		fmt.Fprintln(os.Stderr, "Proxy :", err)
		os.Exit(1)
	}
	c.port = l.Addr().(*net.TCPAddr).Port
	go c.proxy.Servir(l)
	fin := make(chan os.Signal, 1)
	signal.Notify(fin, os.Interrupt, syscall.SIGTERM)
	if *appel != "" {
		if err := c.Appeler(*appel); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		fmt.Printf("Proxy du modem : http://127.0.0.1:%d\n", c.port)
		select {
		case <-fin:
			c.Raccrocher()
		case <-c.fini:
			os.Exit(1)
		}
		return
	}
	instance := filepath.Join(dossier(), "instance.json")
	if *sansFenetre {
		instance = ""
	} else if dejaLance(instance) {
		return
	}
	page, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		os.Exit(1)
	}
	b := make([]byte, 16)
	rand.Read(b)
	jeton, arret := hex.EncodeToString(b), make(chan struct{})
	adresse := "http://" + page.Addr().String() + "/?jeton=" + jeton
	var une sync.Once
	quitter := func() { une.Do(func() { close(arret) }) }
	ouvrir := func() {
		ouvrirFenetre(adresse)
	}
	go c.interfaceWeb(page, jeton, ouvrir, quitter)
	go func() { <-fin; quitter() }()
	if *sansFenetre {
		fmt.Println(adresse)
		<-arret
	} else {
		if b, err := json.Marshal(adresse); err == nil {
			os.WriteFile(instance, b, 0o600)
			defer os.Remove(instance)
		}
		c.mu.Lock()
		pret := c.cfg.verifier() == nil && c.cfg.InternetMdp != ""
		c.mu.Unlock()
		if !pret {
			ouvrir()
		}
		if !boucleIcone(c, func(a string) { c.action(a, ouvrir, quitter) }, arret) {
			c.sansIcone(adresse, pret, quitter, arret)
		}
	}
	c.Raccrocher()
	navigation.fermer()
	reglages.fermer()
}

// Une seule icône à la fois : un second lancement montre les réglages du premier.
func dejaLance(instance string) bool {
	var adresse string
	b, err := os.ReadFile(instance)
	if err != nil || json.Unmarshal(b, &adresse) != nil {
		return false
	}
	base, jeton, ok := strings.Cut(adresse, "/?jeton=")
	if !ok || !strings.HasPrefix(base, "http://127.0.0.1:") {
		return false
	}
	q, err := http.NewRequest("POST", base+"/fenetre", nil)
	if err != nil {
		return false
	}
	q.Header.Set("X-Jeton", jeton)
	r, err := (&http.Client{Timeout: 3 * time.Second, Transport: &http.Transport{}}).Do(q)
	if err != nil {
		return false
	}
	r.Body.Close()
	return r.StatusCode == http.StatusOK
}

// Bureau sans zone de notification : la page sert de fenêtre, et sa fermeture quitte le programme.
func (c *Client) sansIcone(adresse string, ouvrir bool, quitter func(), arret <-chan struct{}) {
	c.mu.Lock()
	c.vu = time.Now()
	c.mu.Unlock()
	if ouvrir {
		if f := ouvrirFenetre(adresse); f != nil {
			debut := time.Now()
			go func() {
				<-f
				if time.Since(debut) > 5*time.Second {
					quitter()
				}
			}()
		}
	}
	for {
		select {
		case <-arret:
			return
		case <-time.After(20 * time.Second):
			c.mu.Lock()
			vieux := time.Since(c.vu) > 4*time.Minute
			c.mu.Unlock()
			if vieux {
				return
			}
		}
	}
}
