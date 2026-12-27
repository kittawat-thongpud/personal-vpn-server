package receivebudget

import (
	"net"
	"testing"
)

func TestBudgets(t *testing.T) {
	for name, expected := range map[string][2]int{
		"": {}, "forward": {425984, 1048576}, "listener": {2097152, 0}, "both": {2097152, 1048576},
		"control": {425984, 0}, "f512": {425984, 524288},
		"l208": {212992, 0}, "l512": {524288, 0}, "l1024": {1048576, 0},
	} {
		l, f, err := budgets(name)
		if err != nil || [2]int{l, f} != expected {
			t.Fatal(name, l, f, err)
		}
	}
	if _, _, err := budgets("unknown"); err == nil {
		t.Fatal("unknown mode")
	}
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
