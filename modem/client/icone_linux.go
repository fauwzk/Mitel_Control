package main

import "github.com/godbus/dbus/v5"

// GNOME sans extension n'affiche pas ces icônes : il faut alors la fenêtre.
func zoneNotification() bool {
	c, err := dbus.ConnectSessionBus()
	if err != nil {
		return false
	}
	defer c.Close()
	v, err := c.Object("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher").GetProperty("org.kde.StatusNotifierWatcher.IsStatusNotifierHostRegistered")
	oui, _ := v.Value().(bool)
	return err == nil && oui
}
