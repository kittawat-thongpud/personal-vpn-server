package libbox

import (
 "context"
 "sync/atomic"
 M "github.com/sagernet/sing/common/metadata"
 "crypto/ecdsa"
 "crypto/elliptic"
 "crypto/rand"
 "crypto/sha256"
 "crypto/tls"
 "crypto/x509"
 "encoding/base64"
 "encoding/json"
 "encoding/pem"
 "math/big"
 "net"
 "net/http"
 "testing"
 "time"
 box "github.com/sagernet/sing-box"
)

// Real QUIC + TLS regression, before the slower Android build. No public
// network, test bypass, user configuration or mock transport is involved.
func TestPersonalHealthHysteriaRepeated(t *testing.T) {
 key,err:=ecdsa.GenerateKey(elliptic.P256(),rand.Reader);if err!=nil{t.Fatal(err)}
 template:=&x509.Certificate{SerialNumber:big.NewInt(1),IPAddresses:[]net.IP{net.ParseIP("127.0.0.1")},NotBefore:time.Now().Add(-time.Hour),NotAfter:time.Now().Add(time.Hour),KeyUsage:x509.KeyUsageDigitalSignature,ExtKeyUsage:[]x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
 der,err:=x509.CreateCertificate(rand.Reader,template,template,&key.PublicKey,key);if err!=nil{t.Fatal(err)}
 keyDER,_:=x509.MarshalECPrivateKey(key)
 certPEM:=string(pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:der}));keyPEM:=string(pem.EncodeToMemory(&pem.Block{Type:"EC PRIVATE KEY",Bytes:keyDER}))
 listener,err:=net.Listen("tcp","127.0.0.1:0");if err!=nil{t.Fatal(err)}
 var deliveries atomic.Int32
 entered:=make(chan struct{},1)
 target:=&http.Server{TLSConfig:&tls.Config{MinVersion:tls.VersionTLS13,Certificates:[]tls.Certificate{{Certificate:[][]byte{der},PrivateKey:key}}},Handler:http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){deliveries.Add(1);if r.URL.Path=="/slow"{w.Write([]byte("198"));w.(http.Flusher).Flush();entered<-struct{}{};<-r.Context().Done();return};w.Write([]byte("198.18.0.1"))})}
 go target.ServeTLS(listener,"","");t.Cleanup(func(){target.Close()})
 udp,err:=net.ListenPacket("udp","127.0.0.1:0");if err!=nil{t.Fatal(err)};port:=udp.LocalAddr().(*net.UDPAddr).Port;udp.Close()
 start:=func(config map[string]any)*box.Box{t.Helper();ctx:=baseContext(nil);raw,_:=json.Marshal(config);options,err:=parseConfig(ctx,string(raw));if err!=nil{t.Fatal(err)};instance,err:=box.New(box.Options{Context:ctx,Options:options});if err!=nil{t.Fatal(err)};if err=instance.Start();err!=nil{t.Fatal(err)};t.Cleanup(func(){instance.Close()});return instance}
 start(map[string]any{"log":map[string]any{"disabled":true},"inbounds":[]any{map[string]any{"type":"hysteria2","listen":"127.0.0.1","listen_port":port,"users":[]any{map[string]any{"password":"fixture"}},"tls":map[string]any{"enabled":true,"certificate":[]string{certPEM},"key":[]string{keyPEM}}}},"outbounds":[]any{map[string]any{"type":"direct","tag":"direct"}}})
 digest:=sha256.Sum256(der)
 client:=start(map[string]any{"log":map[string]any{"disabled":true},"outbounds":[]any{map[string]any{"type":"hysteria2","tag":"tunnel","server":"127.0.0.1","server_port":port,"password":"fixture","tls":map[string]any{"enabled":true,"server_name":"127.0.0.1","certificate_sha256":[]string{base64.StdEncoding.EncodeToString(digest[:])}}}}})
 core:=&PersonalInstance{box:client}
 for i:=0;i<8;i++{result,err:=core.VerifyAt("https://"+listener.Addr().String()+"/ip",certPEM);if err!=nil{t.Fatalf("health %d: %v",i,err)};if result!="198.18.0.1"{t.Fatalf("unexpected authenticated response: %q",result)}}
 pending:=make(chan error,1);go func(){_,err:=core.VerifyAt("https://"+listener.Addr().String()+"/slow",certPEM);pending<-err}()
 select{case <-entered:case <-time.After(3*time.Second):t.Fatal("slow TLS body did not enter")}
 core.CancelPending()
 select{case err:=<-pending:if err==nil{t.Fatal("cancelled probe succeeded")};case <-time.After(time.Second):t.Fatal("probe cancellation waited for HTTP timeout")}
 if _,err:=core.VerifyAt("https://"+listener.Addr().String()+"/ip",certPEM);err!=nil{t.Fatalf("cancel damaged the reusable QUIC core: %v",err)}
 echo:=newDatagramEndpoint(t)
 demandDatagram(t,client,echo)

 // Exercise TLS hostname verification independently from full leaf pins.
 wrong:=digest
 wrong[0]^=1
 for _,mode:=range []string{"ca","wrong_sni","wrong_pin"}{
  security:=map[string]any{"enabled":true,"server_name":"127.0.0.1","certificate":[]string{certPEM}}
  if mode=="wrong_sni"{security["server_name"]="different.invalid"}
  if mode=="wrong_pin"{
   delete(security,"certificate")
   security["certificate_sha256"]=[]string{base64.StdEncoding.EncodeToString(wrong[:])}
  }
  boxClient:=start(map[string]any{"log":map[string]any{"disabled":true},"outbounds":[]any{map[string]any{
   "type":"hysteria2","tag":"tunnel","server":"127.0.0.1","server_port":port,"password":"fixture","tls":security,
  }}})
  before:=deliveries.Load()
  result,e:=(&PersonalInstance{box:boxClient}).VerifyAt("https://"+listener.Addr().String()+"/ip",certPEM)
  if mode=="ca"{
   if e!=nil || result!="198.18.0.1" || deliveries.Load()!=before+1 {t.Fatalf("CA-authenticated transport failed: %v",e)}
   demandDatagram(t,boxClient,echo)
  }else if e==nil || deliveries.Load()!=before {t.Fatalf("%s reached the protected HTTPS endpoint",mode)}
  t.Log("Hysteria 2",mode,"verified")
 }
}

func newDatagramEndpoint(t *testing.T) *net.UDPConn {
 t.Helper()
 receiver,err:=net.ListenUDP("udp4",&net.UDPAddr{IP:net.IPv4(127,0,0,1)})
 if err!=nil{t.Fatal(err)}
 t.Cleanup(func(){receiver.Close()})
 go func(){
  var frame [128]byte
  for {
   n,from,e:=receiver.ReadFromUDP(frame[:]);if e!=nil{return}
   if n==4 && string(frame[:n])=="ping" {receiver.WriteToUDP([]byte("pong"),from)}
  }
 }()
 return receiver
}

func demandDatagram(t *testing.T, instance *box.Box, receiver *net.UDPConn){
 t.Helper()
 out,ok:=instance.Outbound().Outbound("tunnel")
 if !ok{t.Fatal("tunnel missing")}
 ctx,cancel:=context.WithTimeout(context.Background(),5*time.Second)
 defer cancel()
 c,e:=out.DialContext(ctx,"udp",M.ParseSocksaddr(receiver.LocalAddr().String()))
 if e!=nil{t.Fatalf("UDP dial: %v",e)}
 defer c.Close()
 type receipt struct { data string; err error }
 reply:=make(chan receipt,1)
 go func(){
  if _,err:=c.Write([]byte("ping"));err!=nil{reply<-receipt{"",err};return}
  var resp [64]byte
  n,err:=c.Read(resp[:])
  reply<-receipt{string(resp[:n]),err}
 }()
 select{
 case r:=<-reply:
  if r.err!=nil || r.data!="pong"{t.Fatalf("missing authenticated outbound UDP receipt: %v",r.err)}
 case <-ctx.Done():t.Fatal("UDP receipt deadline exceeded")
 }
 t.Log("UDP round trip verified")
}
