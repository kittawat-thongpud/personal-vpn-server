// Package receivebudget applies an explicit effective Linux socket budget.
// Only receive buffers change. There is no packet scheduler or timer.
package receivebudget

import (
	"fmt"
	"net"
	"syscall"
)

const listenerBytes = 416 * 1024
const forwardBytes = 384 * 1024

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

// Listener is called after QUIC has negotiated the socket's receive size.
// A decorated PacketConn without FD access retains the upstream listener.
func Listener(c net.PacketConn) error {
	if udp, ok := c.(socket); ok {
		return set(udp, listenerBytes)
	}
	return nil
}

// Forward applies the budget to the new FD before the first payload is sent.
func Forward(network string, addr *net.UDPAddr) (*net.UDPConn, error) {
	c, err := net.ListenUDP(network, addr)
	if err != nil {
		return nil, err
	}
	if err := set(c, forwardBytes); err != nil {
		_ = c.Close()
		return nil, fmt.Errorf("UDP forwarding socket: %w", err)
	}
	return c, nil
}
