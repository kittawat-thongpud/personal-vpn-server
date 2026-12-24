package tun

import (
    "errors"
    "fmt"
    "net/netip"
    "slices"

    "github.com/sagernet/sing-tun/internal/winipcfg"
    "golang.org/x/sys/windows"
)

type interfaceFamily struct {
    luid winipcfg.LUID
    family winipcfg.AddressFamily
}

func routeFamilies(routeRanges []netip.Prefix) []winipcfg.AddressFamily {
    var families []winipcfg.AddressFamily
    if slices.ContainsFunc(routeRanges, func(p netip.Prefix) bool { return p.Addr().Is4() }) { families = append(families, windows.AF_INET) }
    if slices.ContainsFunc(routeRanges, func(p netip.Prefix) bool { return p.Addr().Is6() }) { families = append(families, windows.AF_INET6) }
    return families
}

// Personal VPN's independent guard now owns the durable strong-host lease.
// Native callbacks MUST NOT mutate physical adapters or retain recovery state
// only in RAM. Every Direct socket checks binding safety before it is opened.
func (t *NativeTun) enforceInterfaceBinding(_ winipcfg.LUID) {}
func (t *NativeTun) restoreWeakHostSend() {}

// The service holds the same adapter open when a terminated process loses
// its rings. Reuse its exact unicast rows instead of cycling their DAD state.
func personalAddresses(luid winipcfg.LUID, family winipcfg.AddressFamily, prefixes []netip.Prefix) error {
    for _, prefix := range prefixes {
        if (family == windows.AF_INET) != prefix.Addr().Is4() {
            return fmt.Errorf("unexpected Wintun address family")
        }
        ip, err := luid.IPAddress(prefix.Addr())
        if err == nil {
            if ip.InterfaceLUID != luid || int(ip.OnLinkPrefixLength) != prefix.Bits() ||
                ip.DadState == winipcfg.DadStateDuplicate || ip.DadState == winipcfg.DadStateInvalid {
                return fmt.Errorf("conflicting Wintun address")
            }
            continue
        }
        if err = luid.AddIPAddress(prefix); err != nil {
            return fmt.Errorf("assign Wintun address: %w", err)
        }
    }
    return nil
}

func personalMatch(row *winipcfg.MibIPforwardRow2, luid winipcfg.LUID, dst netip.Prefix, via netip.Addr, metric uint32) bool {
    return row != nil && row.InterfaceLUID == luid && row.DestinationPrefix.Prefix() == dst &&
        row.NextHop.Addr() == via && row.Metric == metric && row.ValidLifetime == 0xffffffff
}

func personalCreateRoute(row *winipcfg.MibIPforwardRow2, dst netip.Prefix) error {
    err := row.Create()
    if err == nil { return nil }
    if errors.Is(err,windows.ERROR_OBJECT_ALREADY_EXISTS) || errors.Is(err,windows.ERROR_ALREADY_EXISTS) {
        via := row.NextHop.Addr()
        existing, getErr := row.InterfaceLUID.Route(dst, via)
        if getErr == nil && personalMatch(existing, row.InterfaceLUID, dst, via, row.Metric) {
            return nil
        }
    }
    return fmt.Errorf("create Wintun route: %w", err)
}

// This runs while we still own the rings. Never flush a route table or
// mutate an underlay NIC. A crash skips Close and leaves rows for adoption.
func (t *NativeTun) personalRelease() error {
    if t.options.EXP_ExternalConfiguration || !t.options.AutoRoute { return nil }
    luid := winipcfg.LUID(t.adapter.LUID())
    routes, err := t.options.BuildAutoRouteRanges(false)
    if err != nil { return err }
    for _, dst := range routes {
        via := t.options.Inet4GatewayAddr()
        if dst.Addr().Is6() { via = t.options.Inet6GatewayAddr() }
        row, getErr := luid.Route(dst, via)
        if getErr == nil && personalMatch(row, luid, dst, via, 0) {
            err = errors.Join(err, row.Delete())
        }
    }
    for _, prefixes := range [][]netip.Prefix{t.options.Inet4Address, t.options.Inet6Address} {
        for _, prefix := range prefixes {
            ip, getErr := luid.IPAddress(prefix.Addr())
            if getErr == nil && ip.InterfaceLUID == luid && int(ip.OnLinkPrefixLength) == prefix.Bits() {
                err = errors.Join(err, luid.DeleteIPAddress(prefix))
            }
        }
    }
    return errors.Join(err, luid.FlushDNS(windows.AF_INET), luid.FlushDNS(windows.AF_INET6))
}

func addressFamilyName(family winipcfg.AddressFamily) string {
    if family == windows.AF_INET { return "IPv4" }
    return "IPv6"
}
