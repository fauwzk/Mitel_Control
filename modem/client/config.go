package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
)

type Config struct {
	Serveur, Poste, PosteMdp string
	InternetMdp, LocalMdp    string
	Vitesse                  string
	Son                      bool
}

// Visible dans les réglages, le journal et le nom du dossier livré.
const version = "4"

// Sur Mac, dmodemd est construit sans sortie audio et refuse --speaker.
const sonPossible = runtime.GOOS != "darwin"

// Réglages et profils de navigateur. FETS_MODEM_DOSSIER sert aux essais.
func dossier() string {
	d := os.Getenv("FETS_MODEM_DOSSIER")
	if d == "" {
		c, err := os.UserConfigDir()
		if err != nil {
			c = "."
		}
		d = filepath.Join(c, "fets-modem")
	}
	os.MkdirAll(d, 0o700)
	return d
}

func lireConfig() Config {
	c := Config{Serveur: "10.19.13.1", Poste: "1005", Vitesse: "56000", Son: true}
	if b, err := os.ReadFile(filepath.Join(dossier(), "reglages.json")); err == nil {
		json.Unmarshal(b, &c)
	}
	c.Son = c.Son && sonPossible
	return c
}

var (
	hoteValide = regexp.MustCompile(`^[A-Za-z0-9.-]+$`)
	mdpValide  = regexp.MustCompile(`^[^\s@:]+$`)
	numValide  = regexp.MustCompile(`^[0-9]+$`)
)

func (c Config) verifier() error {
	switch {
	case !hoteValide.MatchString(c.Serveur):
		return errors.New("adresse du FreePBX invalide")
	case !numValide.MatchString(c.Poste):
		return errors.New("numéro de poste invalide")
	case !mdpValide.MatchString(c.PosteMdp):
		return errors.New("mot de passe du poste manquant ou invalide")
	case modulations[c.Vitesse] == "":
		return errors.New("vitesse inconnue")
	}
	return nil
}

func (c Config) ecrire() error {
	if err := c.verifier(); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(c, "", "  ")
	f := filepath.Join(dossier(), "reglages.json")
	if err := os.WriteFile(f+".tmp", b, 0o600); err != nil {
		return err
	}
	return os.Rename(f+".tmp", f)
}
