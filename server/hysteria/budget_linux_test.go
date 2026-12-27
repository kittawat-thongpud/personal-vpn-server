package receivebudget

import (
	"net"
	"syscall"
	"testing"
)

func requireBuffer(t *testing.T, c *net.UDPConn, want int) {
	t.Helper()
	defer c.Close()
	raw, err := c.SyscallConn()
	if err != nil {
		t.Fatal(err)
	}
	if err := raw.Control(func(fd uintptr) {
		value, err := syscall.GetsockoptInt(int(fd), syscall.SOL_SOCKET, syscall.SO_RCVBUF)
		if err != nil || value != want {
			t.Errorf("effective receive bytes %d, want %d, error %v", value, want, err)
		}
	}); err != nil {
		t.Fatal(err)
	}
}

func TestProduction(t *testing.T) {
	for _, network := range []string{"udp4", "udp6"} {
		c, err := Forward(network, nil)
		if err != nil {
			t.Fatal(err)
		}
		requireBuffer(t, c, 393216)
	}
	listener, err := net.ListenUDP("udp4", nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := Listener(listener); err != nil {
		t.Fatal(err)
	}
	requireBuffer(t, listener, 425984)
}

func TestSocketReadback(t *testing.T) {
	c, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	if err = set(c, 65536); err != nil {
		t.Fatal(err)
	}
	if err = set(c, 1); err == nil {
		t.Fatal("kernel minimum must be detected")
	}
}
