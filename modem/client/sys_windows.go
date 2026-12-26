package main

import (
	"errors"
	"io"
	"os/exec"
	"sync"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

func cacher(c *exec.Cmd) {
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
}

// Le groupe se ferme avec le client, même s'il plante, et emporte dmodemd.
var (
	groupe   windows.Handle
	unGroupe sync.Once
)

func creerGroupe() {
	g, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return
	}
	i := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	i.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	windows.SetInformationJobObject(g, windows.JobObjectExtendedLimitInformation, uintptr(unsafe.Pointer(&i)), uint32(unsafe.Sizeof(i)))
	groupe = g
}

func lier(c *exec.Cmd) {
	h, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(c.Process.Pid))
	if err == nil {
		unGroupe.Do(creerGroupe)
		windows.AssignProcessToJobObject(groupe, h)
		windows.CloseHandle(h)
	}
}

func arreter(c *exec.Cmd) { c.Process.Kill() }

func ouvrirTerminal(string) (io.ReadWriteCloser, error) {
	return nil, errors.New("inutile sous Windows")
}
