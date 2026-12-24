package libbox

import (
 "context"
 "crypto/tls"
 "net/http/httptrace"
 "strings"
 "testing"
)
func TestPersonalTraceOnlyObservedStages(t *testing.T){
 trace:=newProbeTrace()
 hooks:=httptrace.ContextClientTrace(trace.attach(context.Background()))
 hooks.TLSHandshakeStart()
 hooks.TLSHandshakeDone(tls.ConnectionState{},nil)
 hooks.WroteRequest(httptrace.WroteRequestInfo{})
 value:=trace.snapshot()
 if !strings.Contains(value,"\"tls\":")||!strings.Contains(value,"\"failed_stage\":\"ttfb\"")||strings.Contains(value,"dns"){t.Fatal(value)}
 hooks.GotFirstResponseByte()
 if strings.Contains(trace.snapshot(),"\"failed_stage\":\"ttfb\""){t.Fatal("stale failure")}
}
