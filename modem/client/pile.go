//go:build !ancien

package main

import "net/netip"

func prefixe(a netip.Addr) netip.Prefix { return netip.PrefixFrom(a, 32) }
func adresseIP(a netip.Addr) netip.Addr { return a }
