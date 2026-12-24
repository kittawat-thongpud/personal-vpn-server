//go:build windows

// Standard handles are inherited only from the service. No management port,
// configuration file, custom dial target or command execution interface.
package main

import (
 "bufio"
 "encoding/json"
 "fmt"
 "os"
 "net"
 "strings"
 "sync"
 "sync/atomic"
 "github.com/sagernet/sing-box/experimental/personalvpn"
 "github.com/sagernet/sing-box/experimental/peregrinespec"
)

func main() {
 input:=bufio.NewScanner(os.Stdin)
 input.Buffer(nil,spec.CORE_MAX_COMMAND_BYTES)
 if !input.Scan(){os.Exit(2)}
 paused:=os.Args[len(os.Args)-1]=="--paused"
 var plan struct { Inbounds []struct{ Type string } }
 if json.Unmarshal(input.Bytes(),&plan)!=nil || len(plan.Inbounds)!=1 { os.Exit(2) }
 tun:=plan.Inbounds[0].Type=="tun"
 core,err:=personalvpn.StartMode(".",input.Text(),nil,paused)
 if err!=nil{
  // Only the isolated service fixture opts into native error strings.
  if len(os.Args)==2 && os.Args[1]=="--fixture-startup-diagnostics" {
   fmt.Fprintln(os.Stderr,"core start failed",err)
  }
  os.Exit(3)
 }
 out:=json.NewEncoder(os.Stdout)
 var mu sync.Mutex
 send:=func(data map[string]any){mu.Lock();defer mu.Unlock();_ = out.Encode(data)}
 send(map[string]any{"event":"ready"})
 var epoch uint64
 var serial sync.Mutex
 var cancelled atomic.Uint64
 for input.Scan(){
  switch input.Text(){
  case "verify":
   epoch++
   ticket:=epoch
   go func(){
    serial.Lock()
    defer serial.Unlock()
    result:=map[string]any{"event":"probe","ticket":ticket,"ok":false,"exit":"","reason":"ProbeUnavailable"}
    defer func(){result["rx"]=core.Download();send(result)}()
    for _,url:=range []string{"https://api.ipify.org/","https://icanhazip.com/"}{
        if ticket<=cancelled.Load(){return}
        ip,e:=core.VerifyAt(url,"")
        result["outbound"]=json.RawMessage(core.Trace())
        delete(result,"capture")
        if e!=nil{
            text:=strings.ToLower(e.Error())
            switch {
            case strings.Contains(text,"pin mismatch"):
                result["reason"]="PinRejected";return
            case strings.Contains(text,"reality verification failed"),strings.Contains(text,"authentication failed"),strings.Contains(text,"invalid password"):
                result["reason"]="AuthRejected";return
            }
            continue
        }
        if tun {
            if ticket<=cancelled.Load(){return}
            captured,e:=core.VerifyCapturedAt(url,"")
            result["capture"]=json.RawMessage(core.Trace())
            if e!=nil{result["reason"]="ConnectivityUnknown";continue}
            if !net.ParseIP(ip).Equal(net.ParseIP(captured)){result["reason"]="CaptureMismatch";return}
        }
        result["ok"]=true
        result["exit"]=ip
        result["reason"]=""
        return
    }
   }()
  case "cancel":
   cancelled.Store(epoch)
   if !core.SetPaused(true){core.Close();os.Exit(5)}
   core.CancelPending()
   send(map[string]any{"event":"paused"})
  case "resume":
   if !core.SetPaused(false){core.Close();os.Exit(5)}
   send(map[string]any{"event":"resumed"})
  case "sample":send(map[string]any{"event":"sample","rx":core.Download()})
  case "abort":cancelled.Store(epoch);core.CancelPending()
  case "stats":send(map[string]any{"event":"stats","rx":core.Download(),"tx":core.Upload()})
  case "stop":core.Close(); return
  default:core.Close(); os.Exit(4)
  }
 }
 core.Close()
}
