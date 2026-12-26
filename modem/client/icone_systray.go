//go:build !darwin

package main

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/png"
	"math"
	"runtime"
	"strings"
	"time"

	"fyne.io/systray"
)

var couleurs = map[string]color.RGBA{"libre": {110, 120, 132, 255}, "echec": {190, 45, 38, 255}, "appel": {20, 105, 205, 255},
	"raccroche": {20, 105, 205, 255}, "connecte": {26, 137, 70, 255}}

// Combiné blanc sur un disque de couleur, lissé par 16 points par pixel.
func dessin(c color.RGBA) []byte {
	const n, f = 32, 4
	img := image.NewNRGBA(image.Rect(0, 0, n, n))
	for y := 0; y < n; y++ {
		for x := 0; x < n; x++ {
			fond, blanc := 0, 0
			for k := 0; k < f*f; k++ {
				u, v := float64(x)+(float64(k%f)+.5)/f-n/2, float64(y)+(float64(k/f)+.5)/f-n/2
				if math.Hypot(u, v) > 15.5 {
					continue
				}
				fond++
				a, b := (u+v)*math.Sqrt2/2, (v-u)*math.Sqrt2/2 // axe du combiné à 45°
				anse := math.Abs(a) < 8.5 && b > 1.5 && b < 6
				bouts := math.Abs(a) > 4.2 && math.Abs(a) < 9.5 && b > -3.5 && b < 5
				if anse || bouts {
					blanc++
				}
			}
			if fond > 0 {
				p := func(v uint8) uint8 { return uint8((int(v)*(fond-blanc) + 255*blanc) / fond) }
				img.SetNRGBA(x, y, color.NRGBA{p(c.R), p(c.G), p(c.B), uint8(255 * fond / (f * f))})
			}
		}
	}
	var s bytes.Buffer
	png.Encode(&s, img)
	if runtime.GOOS != "windows" {
		return s.Bytes()
	}
	ico := []byte{0, 0, 1, 0, 1, 0, n, n, 0, 0, 1, 0, 32, 0}
	ico = binary.LittleEndian.AppendUint32(ico, uint32(s.Len()))
	return append(binary.LittleEndian.AppendUint32(ico, 22), s.Bytes()...)
}

// boucleIcone affiche l'icône jusqu'à la fermeture d'arret. Faux si le bureau n'a pas de zone de notification.
func boucleIcone(c *Client, agir func(string), arret <-chan struct{}) bool {
	if !zoneNotification() {
		return false
	}
	images := map[string][]byte{}
	for e, x := range couleurs {
		images[e] = dessin(x)
	}
	pret := func() {
		sur := func(i *systray.MenuItem, a string) {
			go func() {
				for range i.ClickedCh {
					agir(a)
				}
			}()
		}
		var lignes []*systray.MenuItem
		for i := 0; i < 4; i++ {
			l := systray.AddMenuItem("Modem Fets", "")
			l.Disable()
			if i > 0 {
				l.Hide()
			}
			lignes = append(lignes, l)
		}
		systray.AddSeparator()
		var appels []*systray.MenuItem
		for _, n := range numeros {
			i := systray.AddMenuItem("Appeler "+n.Numero+", "+n.Nom, "")
			sur(i, "appeler "+n.Numero)
			appels = append(appels, i)
		}
		page := systray.AddMenuItem("Ouvrir le navigateur du modem", "")
		sur(page, "page")
		fin := systray.AddMenuItem("Raccrocher", "")
		sur(fin, "raccrocher")
		systray.AddSeparator()
		v := systray.AddMenuItem("Vitesse maximale", "")
		choix := map[string]*systray.MenuItem{}
		for _, x := range vitesses {
			choix[x] = v.AddSubMenuItemCheckbox(x+" bit/s", "", false)
			sur(choix[x], "vitesse "+x)
		}
		son := systray.AddMenuItemCheckbox("Entendre le modem", "", false)
		sur(son, "son")
		sur(systray.AddMenuItem("Réglages…", ""), "reglages")
		sur(systray.AddMenuItem("Quitter", ""), "quitter")
		actif := func(i *systray.MenuItem, oui bool) {
			if oui && i.Disabled() {
				i.Enable()
			} else if !oui && !i.Disabled() {
				i.Disable()
			}
		}
		coche := func(i *systray.MenuItem, oui bool) {
			if oui && !i.Checked() {
				i.Check()
			} else if !oui && i.Checked() {
				i.Uncheck()
			}
		}
		avant, vieux := "", make([]string, 4)
		for {
			m := c.menu()
			if m.Etat != avant {
				systray.SetIcon(images[m.Etat])
				avant = m.Etat
			}
			bulle := strings.Join(append([]string{"Modem Fets"}, m.Lignes...), "\n")
			if m.Etat == "connecte" {
				bulle = "Modem " + m.Titre + "\n" + strings.Join(m.Lignes[1:], "\n")
			}
			if r := []rune(bulle); len(r) > 120 { // limite de Windows
				bulle = string(r[:119]) + "…"
			}
			systray.SetTooltip(bulle)
			for i, l := range lignes {
				t := ""
				if i < len(m.Lignes) {
					t = m.Lignes[i]
				}
				if t == vieux[i] {
					continue
				}
				if vieux[i] = t; t == "" {
					l.Hide()
				} else {
					l.SetTitle(t)
					l.Show()
				}
			}
			libre := m.Etat == "libre" || m.Etat == "echec"
			for _, i := range appels {
				actif(i, libre)
			}
			actif(page, m.Etat == "connecte")
			actif(fin, !libre && m.Etat != "raccroche")
			for x, i := range choix {
				coche(i, x == m.Vitesse)
			}
			coche(son, m.Son)
			select {
			case <-arret:
				systray.Quit()
				return
			case <-time.After(time.Second):
			}
		}
	}
	systray.Run(func() { go pret() }, nil)
	return true
}
