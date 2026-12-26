package main

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"strings"
	"sync/atomic"
	"time"

	"gvisor.dev/gvisor/pkg/buffer"
	"gvisor.dev/gvisor/pkg/tcpip"
	"gvisor.dev/gvisor/pkg/tcpip/adapters/gonet"
	"gvisor.dev/gvisor/pkg/tcpip/header"
	"gvisor.dev/gvisor/pkg/tcpip/link/channel"
	"gvisor.dev/gvisor/pkg/tcpip/network/ipv4"
	"gvisor.dev/gvisor/pkg/tcpip/stack"
	"gvisor.dev/gvisor/pkg/tcpip/transport/icmp"
	"gvisor.dev/gvisor/pkg/tcpip/transport/tcp"
	"gvisor.dev/gvisor/pkg/tcpip/transport/udp"
)

// Réseau interne au programme : rien ne change dans les réglages de l'ordinateur.
type Reseau struct {
	pile *stack.Stack
	lien *channel.Endpoint
	dns  []netip.Addr
	stop context.CancelFunc
}

func nouveauReseau(p *PPP) (*Reseau, error) {
	pile := stack.New(stack.Options{
		NetworkProtocols:   []stack.NetworkProtocolFactory{ipv4.NewProtocol},
		TransportProtocols: []stack.TransportProtocolFactory{tcp.NewProtocol, udp.NewProtocol, icmp.NewProtocol4},
	})
	lien := channel.New(128, uint32(p.MTU), "")
	if err := pile.CreateNIC(1, lien); err != nil {
		return nil, errors.New(err.String())
	}
	a := tcpip.ProtocolAddress{Protocol: ipv4.ProtocolNumber, AddressWithPrefix: netip.PrefixFrom(p.IP, 32)}
	if err := pile.AddProtocolAddress(1, a, stack.AddressProperties{}); err != nil {
		return nil, errors.New(err.String())
	}
	pile.SetRouteTable([]tcpip.Route{{Destination: header.IPv4EmptySubnet, NIC: 1}})
	sack := tcpip.TCPSACKEnabled(true)
	pile.SetTransportProtocolOption(tcp.ProtocolNumber, &sack)
	ctx, stop := context.WithCancel(context.Background())
	r := &Reseau{pile: pile, lien: lien, stop: stop}
	for _, d := range p.DNS {
		if d.IsValid() {
			r.dns = append(r.dns, d)
		}
	}
	p.SurPaquet = func(d []byte) {
		if len(d) == 0 || d[0]>>4 != 4 {
			return
		}
		b := stack.NewPacketBuffer(stack.PacketBufferOptions{Payload: buffer.MakeWithData(d)})
		lien.InjectInbound(ipv4.ProtocolNumber, b)
		b.DecRef()
	}
	go func() {
		for {
			b := lien.ReadContext(ctx)
			if b == nil {
				return
			}
			v := b.ToView()
			err := p.EnvoyerIP(v.AsSlice())
			v.Release()
			b.DecRef()
			if err != nil {
				return
			}
		}
	}()
	return r, nil
}

func (r *Reseau) Fermer() {
	r.stop()
	r.lien.Close()
	r.pile.Destroy()
}

func adresse(a netip.AddrPort) tcpip.FullAddress {
	return tcpip.FullAddress{NIC: 1, Addr: a.Addr(), Port: a.Port()}
}

func (r *Reseau) resoudre(ctx context.Context, nom string) (netip.Addr, error) {
	if a, err := netip.ParseAddr(strings.Trim(nom, "[]")); err == nil {
		if a = a.Unmap(); !a.Is4() {
			return a, errors.New("pas d'IPv6 sur le modem")
		}
		return a, nil
	}
	if len(r.dns) == 0 {
		return netip.Addr{}, errors.New("pas de DNS")
	}
	var tour atomic.Uint32
	res := net.Resolver{PreferGo: true, Dial: func(ctx context.Context, proto, _ string) (net.Conn, error) {
		d := adresse(netip.AddrPortFrom(r.dns[int(tour.Add(1)-1)%len(r.dns)], 53))
		if strings.HasPrefix(proto, "tcp") {
			return gonet.DialContextTCP(ctx, r.pile, d, ipv4.ProtocolNumber)
		}
		return gonet.DialUDP(r.pile, nil, &d, ipv4.ProtocolNumber)
	}}
	// Le point final évite les suffixes du réseau de l'ordinateur (http://annee)
	l, err := res.LookupNetIP(ctx, "ip4", strings.TrimSuffix(nom, ".")+".")
	if err != nil {
		return netip.Addr{}, err
	}
	return l[0].Unmap(), nil
}

func (r *Reseau) Joindre(ctx context.Context, _, cible string) (net.Conn, error) {
	ctx, stop := context.WithTimeout(ctx, 60*time.Second)
	defer stop()
	nom, port, err := net.SplitHostPort(cible)
	if err != nil {
		return nil, err
	}
	n, err := strconv.ParseUint(port, 10, 16)
	if err != nil {
		return nil, err
	}
	a, err := r.resoudre(ctx, nom)
	if err != nil {
		return nil, err
	}
	return gonet.DialContextTCP(ctx, r.pile, adresse(netip.AddrPortFrom(a, uint16(n))), ipv4.ProtocolNumber)
}

// Proxy HTTP local : tout ce qu'il reçoit part par le modem, jamais par la connexion normale.
type Proxy struct{ reseau atomic.Pointer[Reseau] }

func (x *Proxy) joindre(ctx context.Context, proto, cible string) (net.Conn, error) {
	r := x.reseau.Load()
	if r == nil {
		return nil, errors.New("le modem n'est pas connecté")
	}
	return r.Joindre(ctx, proto, cible)
}

func (x *Proxy) Servir(l net.Listener) {
	t := &http.Transport{DialContext: x.joindre, DisableCompression: true, MaxConnsPerHost: 4, IdleConnTimeout: 30 * time.Second}
	http.Serve(l, http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		if q.Method == http.MethodConnect {
			x.tunnel(w, q)
			return
		}
		if q.URL.Scheme != "http" || q.URL.Host == "" {
			http.Error(w, "Ce port est le proxy du modem.", http.StatusBadRequest)
			return
		}
		q.RequestURI = ""
		q.Header.Del("Proxy-Connection")
		q.Header.Del("Proxy-Authorization")
		if q.ContentLength == 0 {
			q.Body = nil
		}
		s, err := t.RoundTrip(q)
		if err != nil {
			http.Error(w, "Page injoignable par le modem : "+err.Error(), http.StatusBadGateway)
			return
		}
		defer s.Body.Close()
		s.Header.Del("Connection")
		s.Header.Del("Transfer-Encoding")
		for k, v := range s.Header {
			w.Header()[k] = v
		}
		w.WriteHeader(s.StatusCode)
		tampon := make([]byte, 2048)
		for { // au fil de l'eau : à 300 bit/s, on veut voir la page arriver
			n, err := s.Body.Read(tampon)
			if n > 0 {
				if _, e := w.Write(tampon[:n]); e != nil {
					return
				}
				http.NewResponseController(w).Flush()
			}
			if err != nil {
				return
			}
		}
	}))
}

func (x *Proxy) tunnel(w http.ResponseWriter, q *http.Request) {
	loin, err := x.joindre(q.Context(), "tcp", q.Host)
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadGateway)
		return
	}
	defer loin.Close()
	pres, tampon, err := http.NewResponseController(w).Hijack()
	if err != nil {
		return
	}
	defer pres.Close()
	io.WriteString(pres, "HTTP/1.1 200 OK\r\n\r\n")
	fin := make(chan struct{}, 2)
	go func() { io.Copy(loin, tampon); fin <- struct{}{} }()
	go func() { io.Copy(pres, loin); fin <- struct{}{} }()
	<-fin
}
