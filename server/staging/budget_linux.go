// Package receivebudget applies an explicit effective Linux socket budget.
// This package is compiled into the opt-in staging binary only.
package receivebudget

import (
	"fmt"
	"net"
	"os"
	"syscall"
)

const baselineListener = 2 * 212992
const mib = 1 << 20

type socket interface {
	SetReadBuffer(int) error
	SyscallConn() (syscall.RawConn, error)
}

// The kernel can silently clamp SO_RCVBUF. Require the requested effective
// value, with no change to send buffers, host defaults or capabilities.
func set(conn socket, effective int) error {
	if err := conn.SetReadBuffer(effective / 2); err != nil {
		return err
	}
	raw, err := conn.SyscallConn()
	if err != nil {
		return err
	}
	var actual int
	var sockErr error
	if err := raw.Control(func(fd uintptr) {
		actual, sockErr = syscall.GetsockoptInt(int(fd), syscall.SOL_SOCKET, syscall.SO_RCVBUF)
	}); err != nil {
		return err
	}
	if sockErr != nil {
		return sockErr
	}
	if actual != effective {
		return fmt.Errorf("receive budget clamped: expected %d bytes, got %d", effective, actual)
	}
	return nil
}

func budgets(mode string) (int, int, error) {
	switch mode {
	case "":
		return 0, 0, nil
	case "control":
		return baselineListener, 0, nil
	case "f512":
		return baselineListener, mib / 2, nil
	case "l208":
		return baselineListener / 2, 0, nil
	case "l512":
		return mib / 2, 0, nil
	case "l1024":
		return mib, 0, nil
	case "forward":
		return baselineListener, mib, nil
	case "listener":
		return 2 * mib, 0, nil
	case "both":
		return 2 * mib, mib, nil
	default:
		return 0, 0, fmt.Errorf("invalid PVPN_RX_PROFILE")
	}
}

var listener, forward, configErr = budgets(os.Getenv("PVPN_RX_PROFILE"))

// Called after quic-go has made its own buffer request and before Serve.
// Check the ceiling before accepting any sessions.
func Listener(c net.PacketConn) error {
	if configErr != nil || listener == 0 {
		return configErr
	}
	s, ok := c.(socket)
	if !ok {
		return fmt.Errorf("listener has no Linux socket control")
	}
	if forward > listener {
		if err := set(s, forward); err != nil {
			return err
		}
	}
	return set(s, listener)
}

// Forward wraps only the server's outbound UDP socket constructors.
func Forward(network string, addr *net.UDPAddr) (*net.UDPConn, error) {
	if configErr != nil {
		return nil, configErr
	}
	c, err := net.ListenUDP(network, addr)
	if err != nil || forward == 0 {
		return c, err
	}
	if err := set(c, forward); err != nil {
		_ = c.Close()
		return nil, err
	}
	return c, nil
}
