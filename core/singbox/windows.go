//go:build windows

// Standard handles are inherited only from the service. No management port,
// configuration file, custom dial target or command execution interface.
package main

import (
 "bufio"
 "encoding/json"
 "fmt"
 "os"
 "sync"
 "github.com/sagernet/sing-box/experimental/personalvpn"
 "github.com/sagernet/sing-box/experimental/peregrinespec"
)

func main() {
 input:=bufio.NewScanner(os.Stdin)
 input.Buffer(nil,spec.CORE_MAX_COMMAND_BYTES)
 if !input.Scan(){os.Exit(2)}
 paused:=os.Args[len(os.Args)-1]=="--paused"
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
 for input.Scan(){
  switch input.Text(){
  case "verify":
   epoch++
   ticket:=epoch
   go func(){
    ip,e:=core.Verify()
    send(map[string]any{"event":"probe","ticket":ticket,"ok":e==nil,"exit":ip,"trace":json.RawMessage(core.Trace())})
   }()
  case "cancel":
   if !core.SetPaused(true){core.Close();os.Exit(5)}
   core.CancelPending()
   send(map[string]any{"event":"paused"})
  case "resume":
   if !core.SetPaused(false){core.Close();os.Exit(5)}
   send(map[string]any{"event":"resumed"})
  case "stats":send(map[string]any{"event":"stats","rx":core.Download(),"tx":core.Upload()})
  case "stop":core.Close(); return
  default:core.Close(); os.Exit(4)
  }
 }
 core.Close()
}
