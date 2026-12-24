//go:build !windows

package libbox

import (
 "context"
 "net"
 "time"
 "github.com/sagernet/sing-box/experimental/peregrinespec"
)

func capturedDial(ctx context.Context,network,address string)(net.Conn,error) {
 resolver:=&net.Resolver{PreferGo:true,Dial:func(ctx context.Context, network, _ string)(net.Conn,error){return (&net.Dialer{}).DialContext(ctx,network,"172.29.255.2:53")}}
 dialer:=&net.Dialer{Resolver:resolver,Timeout:time.Duration(spec.PROBE_STAGE_TIMEOUT_MS)*time.Millisecond}
 return dialer.DialContext(ctx,network,address)
}
