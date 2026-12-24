//go:build windows

package libbox

import (
    "context"
    "math/bits"
    "net"
    "os"
    "strings"
    "syscall"
    "golang.org/x/sys/windows"
)

// Both the resolver and HTTPS socket use the current Wintun source address
// and IP_UNICAST_IF. Never retry with the system resolver or an unbound dial.
func capturedDial(ctx context.Context, network, address string) (net.Conn,error) {
    adapter,err:=net.InterfaceByName("PersonalVPN")
    if err!=nil || adapter.Flags&net.FlagUp==0 { return nil,os.ErrInvalid }
    src:=net.IPv4(172,28,255,1)
    addrs,err:=adapter.Addrs()
    if err!=nil{return nil,err}
    found:=false
    for _,item:=range addrs{
        if ip,ok:=item.(*net.IPNet);ok && ip.IP.Equal(src){found=true}
    }
    if !found{return nil,os.ErrInvalid}
    bind:=func(_, _ string, conn syscall.RawConn)error{
        var result error
        e:=conn.Control(func(fd uintptr){
            result=windows.SetsockoptInt(windows.Handle(fd),windows.IPPROTO_IP,31,int(bits.ReverseBytes32(uint32(adapter.Index))))
        })
        if e!=nil{return e}
        return result
    }
    resolver:=&net.Resolver{PreferGo:true,Dial:func(c context.Context,n,_ string)(net.Conn,error){
        dialer:=&net.Dialer{Control:bind}
        if strings.HasPrefix(n,"udp"){
            dialer.LocalAddr=&net.UDPAddr{IP:src}
            return dialer.DialContext(c,"udp4","172.28.255.2:53")
        }
        dialer.LocalAddr=&net.TCPAddr{IP:src}
        return dialer.DialContext(c,"tcp4","172.28.255.2:53")
    }}
    dialer:=&net.Dialer{LocalAddr:&net.TCPAddr{IP:src},Control:bind,Resolver:resolver}
    return dialer.DialContext(ctx,"tcp4",address)
}
