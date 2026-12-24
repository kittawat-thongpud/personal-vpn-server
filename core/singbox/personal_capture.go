package libbox

import (
    "context"
    "errors"
    "fmt"
    "os"
    "runtime"
    "time"

    "github.com/sagernet/sing-box/adapter"
    "github.com/sagernet/sing-box/experimental/peregrinespec"
    "github.com/sagernet/sing-box/option"
)

// The router checks isLocalSource against its own interface snapshot before
// looking up the PID. BFE can retain the correct filters while the new core
// still has a pre-Wintun snapshot. Do not announce ready in that window.
func awaitCaptureSources(parent context.Context, network adapter.NetworkManager, inbounds []option.Inbound) error {
    if runtime.GOOS != "windows" { return nil }
    for _, inbound := range inbounds {
        if inbound.Type != "tun" { continue }
        tun, ok := inbound.Options.(*option.TunInboundOptions)
        if !ok || len(tun.Address)==0 || tun.InterfaceName=="" {
            return errors.New("missing capture identity")
        }
        finder := network.InterfaceFinder()
        visible := func() bool {
            for _, nic := range finder.Interfaces() {
                if nic.Name != tun.InterfaceName { continue }
                for _, want := range tun.Address {
                    found := false
                    for _, got := range nic.Addresses {
                        if got.Addr() == want.Addr() { found = true; break }
                    }
                    if !found { return false }
                }
                return true
            }
            return false
        }
        before := visible()
        deadline, cancel := context.WithTimeout(parent, spec.CORE_BOOT_TIMEOUT_MS*time.Millisecond)
        defer cancel()
        for attempts:=1; ; attempts++ {
            if finder.Update()==nil && visible() {
                if len(os.Args)==2 && os.Args[1]=="--fixture-startup-diagnostics" {
                    fmt.Fprintf(os.Stderr,"capture sources before refresh=%v ready=true refreshes=%d\n",before,attempts)
                }
                break
            }
            select {
            case <-deadline.Done(): return errors.New("capture sources absent from process lookup")
            case <-time.After(spec.CORE_CRASH_BACKOFF_MS*time.Millisecond):
            }
        }
    }
    return nil
}
