package main

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync/atomic"
	"time"
)

type numero struct{ Numero, Nom, Utilisateur, Page string }

var numeros = []numero{
	{"1001", "Internet", "internet", "https://lite.duckduckgo.com/lite/"},
	{"1002", "Web d'autrefois", "internet", "http://annee/"},
	{"1003", "Internet et maison", "local", "https://lite.duckduckgo.com/lite/"},
}

// Mêmes modulations que modem/pc/modem-compose
var modulations = map[string]string{"56000": "90", "33600": "34,0,2400,33600", "28800": "34,0,2400,28800",
	"14400": "132,0,4800,14400", "9600": "132,0,4800,9600", "2400": "122,0,1200,2400", "1200": "22,0,1200,1200", "300": "21,0,300,300"}

// Modem : un dmodemd par appel, arrêté quand on raccroche.
type Modem struct {
	flux   io.ReadWriteCloser
	proc   *exec.Cmd
	mort   chan struct{}
	lignes chan string
	debits string
	refus  atomic.Bool // le FreePBX refuse le poste
	tuyau  *io.PipeReader
}

func cheminDmodemd() (string, error) {
	nom := "dmodemd"
	if runtime.GOOS == "windows" {
		nom += ".exe"
	}
	moi, err := os.Executable()
	if err != nil {
		return "", err
	}
	if r, err := filepath.EvalSymlinks(moi); err == nil {
		moi = r
	}
	c := filepath.Join(filepath.Dir(moi), nom)
	if _, err := os.Stat(c); err != nil {
		return "", fmt.Errorf("%s doit être dans le même dossier que ce programme", nom)
	}
	return c, nil
}

func portLibre(proto string) (int, error) {
	if proto == "udp" {
		c, err := net.ListenPacket("udp4", ":0")
		if err != nil {
			return 0, err
		}
		defer c.Close()
		return c.LocalAddr().(*net.UDPAddr).Port, nil
	}
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return 0, err
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr).Port, nil
}

var tty = regexp.MustCompile("TTY is `([^']+)'")

func demarrerModem(ctx context.Context, c Config, journal io.Writer) (*Modem, error) {
	chemin, err := cheminDmodemd()
	if err != nil {
		return nil, err
	}
	sip, err := portLibre("udp")
	if err != nil {
		return nil, err
	}
	// Pays USA : en FRANCE, le modem refuse de rappeler aussitôt un numéro qui vient d'échouer
	args := []string{"-n", "-d1", "-c", "USA", "--nvram=none"}
	if sonPossible && c.Son {
		args = append(args, "--speaker=default")
	}
	port := 0
	if runtime.GOOS == "windows" {
		if port, err = portLibre("tcp"); err != nil {
			return nil, err
		}
		args = append(args, "--no-tray", fmt.Sprintf("--tcp=127.0.0.1:%d", port))
	}
	m := &Modem{proc: exec.Command(chemin, append(args, "client")...), mort: make(chan struct{})}
	m.proc.Dir = dossier()
	m.proc.Env = append(os.Environ(), "SIP_LOGIN="+c.Poste+":"+c.PosteMdp+"@"+c.Serveur, fmt.Sprintf("SIP_PORT=%d", sip),
		"SIP_REALM=asterisk", "SIP_ACCEPT_FROM="+c.Serveur, "SIP_CODECS=pcma", "SIP_T38=no", "SIP_LOG_LEVEL=3")
	cacher(m.proc)
	lu, ecrit := io.Pipe()
	m.proc.Stdout, m.proc.Stderr = ecrit, ecrit
	if err := m.proc.Start(); err != nil {
		return nil, fmt.Errorf("dmodemd ne démarre pas : %w", err)
	}
	lier(m.proc)
	go func() { m.proc.Wait(); ecrit.Close(); close(m.mort) }()
	terminal := make(chan string, 1)
	go func() {
		for s := bufio.NewScanner(lu); s.Scan(); {
			l := strings.ReplaceAll(s.Text(), c.PosteMdp, "***")
			fmt.Fprintln(journal, l)
			if strings.Contains(l, "SIP: FAILED 401") || strings.Contains(l, "SIP: FAILED 403") {
				m.refus.Store(true)
			}
			if t := tty.FindStringSubmatch(l); t != nil {
				select {
				case terminal <- t[1]:
				default:
				}
			}
		}
		io.Copy(io.Discard, lu)
	}()
	limite, stop := context.WithTimeout(ctx, 15*time.Second)
	defer stop()
	for m.flux == nil {
		select {
		case <-m.mort:
			return nil, errors.New("dmodemd s'est arrêté au démarrage, voir le journal")
		case <-limite.Done():
			m.Tuer()
			return nil, errors.New("dmodemd ne répond pas")
		case t := <-terminal:
			if port == 0 {
				if m.flux, err = ouvrirTerminal(t); err != nil {
					m.Tuer()
					return nil, err
				}
			}
		case <-time.After(200 * time.Millisecond):
			if port != 0 {
				if s, err := net.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", port)); err == nil {
					m.flux = s
				}
			}
		}
	}
	return m, nil
}

func (m *Modem) Tuer() {
	if m.flux != nil {
		m.flux.Close()
	}
	arreter(m.proc)
	select {
	case <-m.mort:
	case <-time.After(3 * time.Second):
		m.proc.Process.Kill()
	}
}

// Lit une ligne à la fois, octet par octet : ce qui suit CONNECT appartient déjà à PPP.
func (m *Modem) demarrerLignes() func() {
	m.lignes = make(chan string, 16)
	r, w := io.Pipe()
	m.tuyau = r
	go func() {
		tampon, ligne, brut := make([]byte, 4096), []byte{}, false
		for {
			n, err := m.flux.Read(tampon)
			for i := 0; i < n; i++ {
				if brut {
					w.Write(tampon[i:n])
					break
				}
				if b := tampon[i]; b == '\n' || b == '\r' {
					if l := string(bytes.TrimSpace(ligne)); l != "" {
						m.lignes <- l
						brut = strings.HasPrefix(l, "CONNECT")
					}
					ligne = ligne[:0]
				} else {
					ligne = append(ligne, b)
				}
			}
			if err != nil {
				w.CloseWithError(errPorteuse)
				close(m.lignes)
				return
			}
		}
	}()
	return func() { r.Close() }
}

func (m *Modem) commande(ctx context.Context, texte string, delai time.Duration, fins ...string) (string, error) {
	if _, err := io.WriteString(m.flux, texte+"\r"); err != nil {
		return "", errPorteuse
	}
	limite := time.After(delai)
	m.debits = ""
	for {
		select {
		case <-ctx.Done():
			return "", ctx.Err()
		case <-limite:
			return "", fmt.Errorf("pas de réponse à %s", texte)
		case l, ok := <-m.lignes:
			if !ok {
				return "", errPorteuse
			}
			if v, ok := strings.CutPrefix(l, "+MCR:"); ok {
				m.debits = strings.TrimSpace(v)
			} else if v, ok := strings.CutPrefix(l, "+MRR:"); ok {
				m.debits += ", " + strings.ReplaceAll(strings.TrimSpace(v), ",", " / ") + " bit/s"
			}
			for _, f := range fins {
				if strings.HasPrefix(l, f) {
					return l, nil
				}
			}
		}
	}
}

var echecs = map[string]string{"NO CARRIER": "l'appel n'a pas abouti", "BUSY": "le numéro est occupé",
	"NO ANSWER": "personne ne répond", "NO DIALTONE": "pas de tonalité",
	"NO DIAL TONE": "pas de tonalité", "ERROR": "le modem a refusé la commande"}

// Composer renvoie la modulation et les débits annoncés (+MCR, +MRR), ou la ligne CONNECT.
func (m *Modem) Composer(ctx context.Context, n, vitesse string, son bool) (string, error) {
	hp := "M0"
	if son {
		hp = "M1L2"
	}
	var err error
	for i := 0; i < 3; i++ {
		if _, err = m.commande(ctx, "ATZ", 4*time.Second, "OK"); err == nil || ctx.Err() != nil {
			break
		}
	}
	for _, c := range []string{"ATX3" + hp, "ATS117=2", "AT+MR=1", "AT+MS=" + modulations[vitesse]} {
		if err != nil {
			return "", err
		}
		var l string
		if l, err = m.commande(ctx, c, 5*time.Second, "OK", "ERROR"); err == nil && l != "OK" {
			err = fmt.Errorf("le modem refuse %s", c)
		}
	}
	if err != nil {
		return "", err
	}
	l, err := m.commande(ctx, "ATDT"+n, 100*time.Second, "CONNECT", "NO CARRIER", "BUSY", "NO ANSWER", "NO DIALTONE", "NO DIAL TONE", "ERROR")
	if err == nil {
		if e := echecs[l]; e != "" {
			err = errors.New(e)
			if m.refus.Load() {
				err = errors.New("le FreePBX refuse ce poste : vérifier son numéro et son mot de passe")
			}
		}
	}
	if m.debits != "" {
		l = m.debits
	}
	return l, err
}

// Raccrocher : une touche arrête la numérotation ; +++ puis ATH ferme un appel établi.
func (m *Modem) Raccrocher() {
	fin := make(chan struct{})
	go func() {
		defer close(fin)
		io.WriteString(m.flux, "\r")
		time.Sleep(1200 * time.Millisecond)
		io.WriteString(m.flux, "+++")
		time.Sleep(1200 * time.Millisecond)
		io.WriteString(m.flux, "ATH\r")
		time.Sleep(800 * time.Millisecond) // le temps d'envoyer le BYE au FreePBX
	}()
	select {
	case <-fin:
	case <-m.mort:
	case <-time.After(5 * time.Second):
	}
	m.Tuer()
}

type fluxPPP struct {
	io.Reader
	io.Writer
}

func (m *Modem) Flux() io.ReadWriter { return fluxPPP{m.tuyau, m.flux} }
