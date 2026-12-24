package libbox

import (
 "context"
 "crypto/tls"
 "encoding/json"
 "net"
 "net/http/httptrace"
 "sync"
 "time"

 "github.com/sagernet/sing-box/experimental/peregrinespec"
)

// A dial can include work inside the remote proxy. Do not invent resolver or
// endpoint TLS timings when the transport doesn't report those operations.
type probeTrace struct {
 mu sync.Mutex
 starts map[spec.ProbeStage]time.Time
 values map[spec.ProbeStage]int64
 status int
 last spec.ProbeStage
}
func newProbeTrace()*probeTrace{
 return &probeTrace{starts:make(map[spec.ProbeStage]time.Time),values:make(map[spec.ProbeStage]int64)}
}
func(t *probeTrace)begin(stage spec.ProbeStage){
 t.mu.Lock();defer t.mu.Unlock()
 t.starts[stage]=time.Now()
 t.last=stage
}
func(t *probeTrace)end(stage spec.ProbeStage){
 t.mu.Lock();defer t.mu.Unlock()
 if at,ok:=t.starts[stage];ok{
  t.values[stage]=time.Since(at).Milliseconds()
  delete(t.starts,stage)
  if t.last==stage{t.last=""}
 }
}
func(t *probeTrace)dial(open func(context.Context,string,string)(net.Conn,error))func(context.Context,string,string)(net.Conn,error){
 return func(ctx context.Context,network,address string)(net.Conn,error){
  t.begin(spec.ProbeStagedial)
  c,err:=open(ctx,network,address)
  if err==nil{t.end(spec.ProbeStagedial)}
  return c,err
 }
}
func(t *probeTrace)attach(ctx context.Context)context.Context{
 return httptrace.WithClientTrace(ctx,&httptrace.ClientTrace{
  DNSStart:func(httptrace.DNSStartInfo){t.begin(spec.ProbeStagedns)},
  DNSDone:func(i httptrace.DNSDoneInfo){if i.Err==nil{t.end(spec.ProbeStagedns);t.mu.Lock();if _,ok:=t.starts[spec.ProbeStagedial];ok{t.last=spec.ProbeStagedial};t.mu.Unlock()}},
  TLSHandshakeStart:func(){t.begin(spec.ProbeStagetls)},
  TLSHandshakeDone:func(_ tls.ConnectionState,err error){if err==nil{t.end(spec.ProbeStagetls)}},
  WroteRequest:func(i httptrace.WroteRequestInfo){if i.Err==nil{t.begin(spec.ProbeStagettfb)}},
  GotFirstResponseByte:func(){t.end(spec.ProbeStagettfb)},
 })
}
func(t *probeTrace)snapshot()string{
 t.mu.Lock();defer t.mu.Unlock()
 for stage,at:=range t.starts{t.values[stage]=time.Since(at).Milliseconds()}
 b,_:=json.Marshal(map[string]any{"stages_ms":t.values,"failed_stage":t.last,"http_status":t.status})
 return string(b)
}
