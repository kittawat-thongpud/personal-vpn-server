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
 core,err:=personalvpn.Start(".",input.Text(),nil)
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
 busy:=make(chan struct{},1)
 for input.Scan(){
  switch input.Text(){
  case "verify":
   select {case busy<-struct{}{}:default:continue}
   go func(){
    ip,e:=core.Verify()
    <-busy
    send(map[string]any{"event":"probe","ok":e==nil,"exit":ip,"trace":json.RawMessage(core.Trace())})
   }()
  case "cancel":core.CancelPending()
  case "stats":send(map[string]any{"event":"stats","rx":core.Download(),"tx":core.Upload()})
  case "stop":core.Close(); return
  default:core.Close(); os.Exit(4)
  }
 }
 core.Close()
}
