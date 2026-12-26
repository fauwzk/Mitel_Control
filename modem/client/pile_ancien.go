//go:build ancien

package main

import (
	"net/netip"

	"gvisor.dev/gvisor/pkg/tcpip"
)

// gVisor de 2023, le dernier qui se compile avec Go 1.20 (High Sierra)

func prefixe(a netip.Addr) tcpip.AddressWithPrefix {
	return tcpip.AddressWithPrefix{Address: adresseIP(a), PrefixLen: 32}
}

func adresseIP(a netip.Addr) tcpip.Address { return tcpip.AddrFrom4(a.As4()) }
