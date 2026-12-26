package main

import (
	"bufio"
	_ "embed"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"time"
)

//go:embed icone.js
var scriptIcone []byte

// boucleIcone affiche l'icône jusqu'à la fermeture d'arret. Faux si osascript n'y arrive pas.
func boucleIcone(c *Client, agir func(string), arret <-chan struct{}) bool {
	script, etat := filepath.Join(dossier(), "icone.js"), filepath.Join(dossier(), "etat.json")
	ecrire := func() {
		if os.WriteFile(etat+".tmp", c.menu().json(), 0o600) == nil {
			os.Rename(etat+".tmp", etat)
		}
	}
	ecrire()
	defer os.Remove(etat)
	if os.WriteFile(script, scriptIcone, 0o600) != nil {
		return false
	}
	p := exec.Command("/usr/bin/osascript", "-l", "JavaScript", script, etat)
	p.Stderr = c.journal
	sortie, err := p.StdoutPipe()
	if err != nil || p.Start() != nil {
		return false
	}
	debut, fini := time.Now(), make(chan struct{})
	go func() {
		for s := bufio.NewScanner(sortie); s.Scan(); {
			if t := s.Text(); t != "" {
				agir(t)
			}
		}
		p.Wait()
		close(fini)
	}()
	t := time.NewTicker(time.Second)
	defer t.Stop()
	for {
		select {
		case <-arret:
			p.Process.Kill()
			<-fini
			return true
		case <-fini:
			fmt.Fprintln(c.journal, "L'icône s'est arrêtée")
			return time.Since(debut) > 5*time.Second && fermee(arret)
		case <-t.C:
			ecrire()
		}
	}
}

func fermee(c <-chan struct{}) bool {
	select {
	case <-c:
		return true
	default:
		return false
	}
}
