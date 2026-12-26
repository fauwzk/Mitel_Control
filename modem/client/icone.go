package main

import (
	"encoding/json"
	"fmt"
	"strings"
	"time"
)

// Ce que montre l'icône près de l'horloge. Les mêmes données servent aux trois systèmes.
type menu struct {
	Etat, Titre, Vitesse string // Etat : libre, echec, appel, connecte, raccroche
	Lignes               []string
	Son, SonPossible     bool
}

type mesure struct {
	quand      time.Time
	recu, emis uint64
}

var vitesses = []string{"56000", "33600", "28800", "14400", "9600", "2400", "1200", "300"}

func taille(n float64) string {
	for _, u := range []string{"o", "Ko", "Mo"} {
		if n < 1000 || u == "Mo" {
			if u == "o" || n >= 100 {
				return fmt.Sprintf("%.0f %s", n, u)
			}
			return strings.Replace(fmt.Sprintf("%.1f %s", n, u), ".", ",", 1)
		}
		n /= 1000
	}
	return ""
}

func (c *Client) menu() menu {
	c.mu.Lock()
	defer c.mu.Unlock()
	m := menu{Etat: c.etat, Vitesse: c.cfg.Vitesse, Son: c.cfg.Son, SonPossible: sonPossible, Lignes: []string{c.detail}}
	if c.etat == "libre" && c.echec {
		m.Etat = "echec"
	}
	if c.etat != "libre" {
		m.Titre = c.num.Numero
	}
	if c.ppp == nil {
		c.mesures = nil
		return m
	}
	// Moyenne sur 10 secondes : à basse vitesse, un seul paquet met plusieurs secondes à passer
	ici := mesure{time.Now(), c.ppp.Recu.Load(), c.ppp.Emis.Load()}
	c.mesures = append(c.mesures, ici)
	for ici.quand.Sub(c.mesures[0].quand) > 10*time.Second {
		c.mesures = c.mesures[1:]
	}
	recu, emis := 0.0, 0.0
	if s := ici.quand.Sub(c.mesures[0].quand).Seconds(); s > 0.5 {
		recu, emis = float64(ici.recu-c.mesures[0].recu)/s, float64(ici.emis-c.mesures[0].emis)/s
	}
	d := int(time.Since(c.debut).Seconds())
	m.Titre += fmt.Sprintf(" ↓ %s/s ↑ %s/s", taille(recu), taille(emis))
	m.Lignes = []string{c.num.Numero + ", " + c.num.Nom, strings.TrimPrefix(c.connect, "CONNECT "),
		fmt.Sprintf("Reçu : %s, envoyé : %s", taille(float64(ici.recu)), taille(float64(ici.emis))),
		fmt.Sprintf("Durée : %02d:%02d:%02d", d/3600, d/60%60, d%60)}
	return m
}

func (m menu) json() []byte {
	b, _ := json.Marshal(m)
	return b
}

// action exécute un choix du menu. ouvrir affiche la page de réglages.
func (c *Client) action(texte string, ouvrir, quitter func()) {
	verbe, valeur, _ := strings.Cut(texte, " ")
	switch verbe {
	case "appeler":
		if err := c.Appeler(valeur); err != nil {
			c.mu.Lock()
			c.detail, c.echec = "Impossible : "+err.Error()+".", true
			c.mu.Unlock()
			ouvrir()
		}
	case "raccrocher":
		go c.Raccrocher()
	case "page":
		c.mu.Lock()
		p, ok := c.num.Page, c.etat == "connecte"
		c.mu.Unlock()
		if ok {
			ouvrirNavigation(c.port, p)
		}
	case "vitesse", "son":
		c.mu.Lock()
		n := c.cfg
		if verbe == "son" {
			n.Son = !n.Son && sonPossible
		} else {
			n.Vitesse = valeur
		}
		if n.ecrire() == nil {
			c.cfg = n
		}
		c.mu.Unlock()
	case "reglages":
		ouvrir()
	case "quitter":
		quitter()
	}
}
