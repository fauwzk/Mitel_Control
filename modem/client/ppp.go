package main

import (
	"bytes"
	"context"
	"crypto/md5"
	"crypto/rand"
	"encoding/binary"
	"errors"
	"io"
	"net/netip"
	"sync"
	"sync/atomic"
	"time"
)

// PPP côté client, juste ce que demande le pppd de fets-modem : LCP, CHAP-MD5 ou PAP, IPCP avec DNS.

const (
	protoIP   = 0x0021
	protoIPCP = 0x8021
	protoLCP  = 0xc021
	protoPAP  = 0xc023
	protoCHAP = 0xc223

	confReq, confAck, confNak, confRej  = 1, 2, 3, 4
	termReq, termAck, codeRej, protoRej = 5, 6, 7, 8
	echoReq, echoRep                    = 9, 10
	essaisMax                           = 20
)

var errPorteuse = errors.New("la ligne a été coupée")

type option struct {
	t byte
	d []byte
}

type PPP struct {
	flux                io.ReadWriter
	utilisateur, passe  string
	mru                 uint16
	relance             time.Duration
	Recu, Emis          atomic.Uint64
	IP                  netip.Addr
	DNS                 [2]netip.Addr
	MTU                 uint16
	Pret                chan struct{}
	SurPaquet           func([]byte)
	verrou              sync.Mutex
	accm                uint32
	magie               uint32
	id                  byte
	lcp, ipcp           []option
	lcpMoi, lcpLui      bool
	ipMoi, ipLui        bool
	auth                uint16
	authOK              bool
	envois, sansReponse int
	pret                bool
}

func nouveauPPP(flux io.ReadWriter, utilisateur, passe string, lent bool) *PPP {
	var m [4]byte
	rand.Read(m[:])
	p := &PPP{flux: flux, utilisateur: utilisateur, passe: passe, mru: 1500, relance: 3 * time.Second,
		accm: 0xffffffff, magie: binary.BigEndian.Uint32(m[:]), Pret: make(chan struct{}), MTU: 1500}
	if lent { // mêmes réglages que fets-modem.py à 1200 bit/s et moins
		p.mru, p.relance = 296, 12*time.Second
	}
	p.lcp = []option{{1, binary.BigEndian.AppendUint16(nil, p.mru)}, {2, []byte{0, 0, 0, 0}},
		{5, binary.BigEndian.AppendUint32(nil, p.magie)}, {7, nil}, {8, nil}}
	zero := []byte{0, 0, 0, 0}
	p.ipcp = []option{{3, zero}, {129, zero}, {131, zero}}
	return p
}

var tableFCS = func() (t [256]uint16) {
	for i := range t {
		v := uint16(i)
		for k := 0; k < 8; k++ {
			if v&1 != 0 {
				v = v>>1 ^ 0x8408
			} else {
				v >>= 1
			}
		}
		t[i] = v
	}
	return
}()

func fcs(d []byte) uint16 {
	f := uint16(0xffff)
	for _, b := range d {
		f = f>>8 ^ tableFCS[byte(f)^b]
	}
	return f
}

func trame(proto uint16, d []byte, accm uint32) []byte {
	brut := append([]byte{0xff, 0x03, byte(proto >> 8), byte(proto)}, d...)
	brut = binary.LittleEndian.AppendUint16(brut, ^fcs(brut))
	s := make([]byte, 0, len(brut)+len(brut)/8+2)
	s = append(s, 0x7e)
	for _, b := range brut {
		if b == 0x7e || b == 0x7d || b < 32 && accm>>b&1 != 0 {
			s = append(s, 0x7d, b^0x20)
		} else {
			s = append(s, b)
		}
	}
	return append(s, 0x7e)
}

func (p *PPP) envoyer(proto uint16, d []byte) error {
	p.verrou.Lock()
	defer p.verrou.Unlock()
	accm := p.accm
	if proto == protoLCP {
		accm = 0xffffffff
	}
	t := trame(proto, d, accm)
	n, err := p.flux.Write(t)
	p.Emis.Add(uint64(n))
	return err
}

func (p *PPP) EnvoyerIP(d []byte) error { return p.envoyer(protoIP, d) }

func (p *PPP) controle(proto uint16, code, id byte, d []byte) error {
	t := binary.BigEndian.AppendUint16([]byte{code, id}, uint16(len(d)+4))
	return p.envoyer(proto, append(t, d...))
}

func encoder(o []option) (s []byte) {
	for _, x := range o {
		s = append(append(s, x.t, byte(len(x.d)+2)), x.d...)
	}
	return
}

func decoder(d []byte) (o []option) {
	for len(d) >= 2 && d[1] >= 2 && int(d[1]) <= len(d) {
		o = append(o, option{d[0], d[2:d[1]]})
		d = d[d[1]:]
	}
	return
}

func (p *PPP) proposer(proto uint16) error {
	o := p.lcp
	if proto == protoIPCP {
		o = p.ipcp
	}
	p.id++
	p.envois++
	return p.controle(proto, confReq, p.id, encoder(o))
}

// Lit les trames jusqu'à la coupure. « NO CARRIER » arrive en clair, entre deux trames.
func (p *PPP) lire(sortie chan<- []byte, fin <-chan struct{}) error {
	tampon, t, echap := make([]byte, 4096), []byte{}, false
	for {
		n, err := p.flux.Read(tampon)
		p.Recu.Add(uint64(n))
		for _, b := range tampon[:n] {
			switch {
			case b == 0x7e:
				if len(t) >= 4 && fcs(t) == 0xf0b8 {
					select {
					case sortie <- bytes.Clone(t[:len(t)-2]):
					case <-fin:
						return nil
					}
				}
				t, echap = t[:0], false
			case b == 0x7d:
				echap = true
			default:
				if echap {
					b, echap = b^0x20, false
				}
				if len(t) < 4096 {
					t = append(t, b)
				}
				if b == '\n' && bytes.HasSuffix(t, []byte("\r\nNO CARRIER\r\n")) {
					return errPorteuse
				}
			}
		}
		if err != nil {
			return errPorteuse
		}
	}
}

// Lancer négocie puis relaie les paquets, jusqu'à la fin de l'appel.
func (p *PPP) Lancer(ctx context.Context) error {
	trames, finLecture, fin := make(chan []byte, 32), make(chan error, 1), make(chan struct{})
	defer close(fin)
	go func() { finLecture <- p.lire(trames, fin) }()
	if err := p.proposer(protoLCP); err != nil {
		return errPorteuse
	}
	relance, echo := time.NewTicker(p.relance), time.NewTicker(20*time.Second)
	defer relance.Stop()
	defer echo.Stop()
	for {
		var err error
		select {
		case <-ctx.Done():
			p.controle(protoLCP, termReq, p.id+1, nil)
			return ctx.Err()
		case err := <-finLecture:
			return err
		case t := <-trames:
			err = p.recevoir(t)
		case <-relance.C:
			if p.pret {
				break
			}
			if p.envois > essaisMax {
				return errors.New("le serveur modem ne répond pas")
			}
			if !p.lcpMoi {
				err = p.proposer(protoLCP)
			} else if p.lcpLui && p.authOK && !p.ipMoi {
				err = p.proposer(protoIPCP)
			} else {
				p.envois++
				if p.lcpLui && p.auth == protoPAP && !p.authOK {
					err = p.pap()
				}
			}
		case <-echo.C:
			if !p.pret {
				break
			}
			if p.sansReponse++; p.sansReponse > 4 {
				return errPorteuse
			}
			p.id++
			err = p.controle(protoLCP, echoReq, p.id, binary.BigEndian.AppendUint32(nil, p.magie))
		}
		if err != nil {
			return err
		}
	}
}

func (p *PPP) pap() error {
	p.id++
	d := append([]byte{byte(len(p.utilisateur))}, p.utilisateur...)
	return p.controle(protoPAP, 1, p.id, append(append(d, byte(len(p.passe))), p.passe...))
}

func (p *PPP) recevoir(t []byte) error {
	if len(t) > 1 && t[0] == 0xff && t[1] == 0x03 {
		t = t[2:]
	}
	if len(t) < 2 {
		return nil
	}
	proto := uint16(t[0])
	if t[0]&1 != 0 {
		t = t[1:]
	} else {
		proto, t = proto<<8|uint16(t[1]), t[2:]
	}
	p.sansReponse = 0
	if proto == protoIP {
		if p.pret && p.SurPaquet != nil {
			p.SurPaquet(t)
		}
		return nil
	}
	if proto != protoLCP && proto != protoIPCP && proto != protoCHAP && proto != protoPAP {
		if p.lcpMoi && p.lcpLui { // compression, IPv6 : non gérés
			p.id++
			return p.controle(protoLCP, protoRej, p.id, append([]byte{byte(proto >> 8), byte(proto)}, t...))
		}
		return nil
	}
	if len(t) < 4 {
		return nil
	}
	code, id, l := t[0], t[1], int(binary.BigEndian.Uint16(t[2:]))
	if l < 4 || l > len(t) {
		return nil
	}
	d := t[4:l]
	switch proto {
	case protoLCP:
		return p.recevoirLCP(code, id, d)
	case protoIPCP:
		if !p.authOK {
			return nil
		}
		return p.recevoirIPCP(code, id, d)
	case protoCHAP:
		return p.recevoirCHAP(code, id, d)
	}
	switch code { // PAP
	case 2:
		return p.authentifie()
	case 3:
		return errors.New("utilisateur ou mot de passe du modem refusé")
	}
	return nil
}

func (p *PPP) recevoirCHAP(code, id byte, d []byte) error {
	switch code {
	case 1:
		if len(d) < 1 || len(d) < 1+int(d[0]) {
			return nil
		}
		h := md5.Sum(append(append([]byte{id}, p.passe...), d[1:1+d[0]]...))
		return p.controle(protoCHAP, 2, id, append(append([]byte{16}, h[:]...), p.utilisateur...))
	case 3:
		return p.authentifie()
	case 4:
		return errors.New("utilisateur ou mot de passe du modem refusé")
	}
	return nil
}

func (p *PPP) authentifie() error {
	if p.authOK {
		return nil
	}
	p.authOK, p.envois = true, 0
	return p.proposer(protoIPCP)
}

func (p *PPP) recevoirLCP(code, id byte, d []byte) error {
	switch code {
	case confReq:
		if p.pret {
			return errPorteuse // le serveur recommence tout
		}
		var refus, nak []option
		accm, mtu, auth := uint32(0xffffffff), uint16(1500), uint16(0)
		for _, o := range decoder(d) {
			switch {
			case o.t == 1 && len(o.d) == 2:
				if v := binary.BigEndian.Uint16(o.d); v < mtu {
					mtu = v
				}
			case o.t == 2 && len(o.d) == 4:
				accm = binary.BigEndian.Uint32(o.d)
			case o.t == 3 && bytes.Equal(o.d, []byte{0xc2, 0x23, 5}):
				auth = protoCHAP
			case o.t == 3 && bytes.Equal(o.d, []byte{0xc0, 0x23}):
				auth = protoPAP
			case o.t == 3:
				nak = append(nak, option{3, []byte{0xc2, 0x23, 5}})
			case o.t == 5 || o.t == 7 || o.t == 8:
			default:
				refus = append(refus, o)
			}
		}
		if refus != nil {
			return p.controle(protoLCP, confRej, id, encoder(refus))
		}
		if nak != nil {
			return p.controle(protoLCP, confNak, id, encoder(nak))
		}
		if err := p.controle(protoLCP, confAck, id, d); err != nil {
			return err
		}
		p.verrou.Lock()
		p.accm = accm
		p.verrou.Unlock()
		if p.mru < mtu {
			mtu = p.mru
		}
		p.MTU, p.auth, p.lcpLui = mtu, auth, true
		return p.lcpOuvert()
	case confAck:
		if id == p.id && !p.lcpMoi {
			p.lcpMoi = true
			return p.lcpOuvert()
		}
	case confNak, confRej:
		if id == p.id && !p.lcpMoi {
			p.lcp = corriger(p.lcp, decoder(d), code)
			return p.proposer(protoLCP)
		}
	case termReq:
		p.controle(protoLCP, termAck, id, nil)
		return errors.New("le serveur modem a raccroché")
	case echoReq:
		if len(d) < 4 {
			return nil
		}
		return p.controle(protoLCP, echoRep, id, append(binary.BigEndian.AppendUint32(nil, p.magie), d[4:]...))
	}
	return nil
}

func (p *PPP) lcpOuvert() error {
	if !p.lcpMoi || !p.lcpLui || p.authOK {
		return nil
	}
	p.envois = 0
	switch p.auth {
	case 0:
		return p.authentifie()
	case protoPAP:
		return p.pap()
	}
	return nil
}

func corriger(o, recues []option, code byte) (s []option) {
	for _, x := range o {
		garder := true
		for _, r := range recues {
			if r.t == x.t {
				x.d, garder = bytes.Clone(r.d), code == confNak
			}
		}
		if garder {
			s = append(s, x)
		}
	}
	return
}

func (p *PPP) recevoirIPCP(code, id byte, d []byte) error {
	switch code {
	case confReq:
		var refus []option
		for _, o := range decoder(d) {
			if o.t != 3 {
				refus = append(refus, o)
			}
		}
		if refus != nil {
			return p.controle(protoIPCP, confRej, id, encoder(refus))
		}
		p.ipLui = true
		if err := p.controle(protoIPCP, confAck, id, d); err != nil {
			return err
		}
	case confAck:
		if id == p.id {
			p.ipMoi = true
		}
	case confNak, confRej:
		if id == p.id && !p.ipMoi {
			p.ipcp = corriger(p.ipcp, decoder(d), code)
			return p.proposer(protoIPCP)
		}
	case termReq:
		return errors.New("le serveur modem a raccroché")
	}
	if p.ipMoi && p.ipLui && !p.pret {
		for _, o := range p.ipcp {
			a, ok := netip.AddrFromSlice(o.d)
			if !ok || a.IsUnspecified() {
				continue
			}
			switch o.t {
			case 3:
				p.IP = a
			case 129:
				p.DNS[0] = a
			case 131:
				p.DNS[1] = a
			}
		}
		if !p.IP.IsValid() {
			return errors.New("le serveur modem n'a pas donné d'adresse")
		}
		p.pret = true
		close(p.Pret)
	}
	return nil
}
