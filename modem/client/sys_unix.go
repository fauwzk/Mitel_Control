//go:build !windows

package main

import (
	"io"
	"os"
	"os/exec"
	"syscall"

	"golang.org/x/term"
)

func cacher(*exec.Cmd) {}

func lier(*exec.Cmd) {} // le terminal fermé suffit : dmodemd raccroche

func arreter(c *exec.Cmd) { c.Process.Signal(syscall.SIGTERM) }

func ouvrirTerminal(chemin string) (io.ReadWriteCloser, error) {
	f, err := os.OpenFile(chemin, os.O_RDWR|syscall.O_NOCTTY|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, err
	}
	// Pas f.Fd() : il rendrait la lecture bloquante, et Close n'y mettrait pas fin
	c, err := f.SyscallConn()
	if err == nil {
		var e error
		err = c.Control(func(fd uintptr) { _, e = term.MakeRaw(int(fd)) })
		if err == nil {
			err = e
		}
	}
	if err != nil {
		f.Close()
		return nil, err
	}
	return f, nil
}
