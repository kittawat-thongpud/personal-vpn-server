//go:build windows

package libbox

import (
    "bytes"
    "context"
    "crypto/ecdh"
    "crypto/ecdsa"
    "crypto/elliptic"
    "crypto/rand"
    "crypto/sha256"
    "crypto/tls"
    "crypto/x509"
    "encoding/base64"
    "encoding/hex"
    "encoding/json"
    "encoding/pem"
    "fmt"
    "math/big"
    "net"
    "net/http"
    "os"
    "os/exec"
    "path/filepath"
    "sync/atomic"
    "testing"
    "time"
    box "github.com/sagernet/sing-box"
)

// Windows CI only. The service connects to the runner's own non-loopback
// interface. Both gateways accept fresh credentials and only relay to the
// private HTTPS fixture. Nothing here is compiled into a distributed binary.
func TestServiceUplink(t *testing.T) {
    if os.Getenv("RUNNER_ENVIRONMENT")!="github-hosted" { t.Fatal("Hosted runner required") }
    host:=os.Getenv("PVN_UPLINK")
    ip:=net.ParseIP(host)
    if ip.To4()==nil || !ip.IsPrivate() { t.Fatal("Expected a local private IPv4 address") }
    local,err:=net.InterfaceAddrs();if err!=nil{t.Fatal(err)}
    found:=false
    for _,a:=range local { if addr,_,_:=net.ParseCIDR(a.String());addr.Equal(ip){found=true} }
    if !found { t.Fatal("Non-local fixture") }
    key,err:=ecdsa.GenerateKey(elliptic.P256(),rand.Reader); if err!=nil{t.Fatal(err)}
    cert:=&x509.Certificate{SerialNumber:big.NewInt(1),DNSNames:[]string{"fixture.local"},NotBefore:time.Now().Add(-time.Hour),NotAfter:time.Now().Add(time.Hour),KeyUsage:x509.KeyUsageDigitalSignature,ExtKeyUsage:[]x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
    der,err:=x509.CreateCertificate(rand.Reader,cert,cert,&key.PublicKey,key); if err!=nil {t.Fatal(err)}
    keyDER,err:=x509.MarshalECPrivateKey(key);if err!=nil {t.Fatal(err)}
    certPEM:=string(pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:der}))
    keyPEM:=string(pem.EncodeToMemory(&pem.Block{Type:"EC PRIVATE KEY",Bytes:keyDER}))
    fingerprint:=fmt.Sprintf("%x",sha256.Sum256(der))
    listener,err:=net.Listen("tcp4","127.0.0.1:0"); if err!=nil {t.Fatal(err)}
    targetPort:=listener.Addr().(*net.TCPAddr).Port
    var deliveries, closed atomic.Int32
    origin:=&http.Server{ConnState:func(_ net.Conn,s http.ConnState){if s==http.StateClosed{closed.Add(1)}},
        TLSConfig:&tls.Config{MinVersion:tls.VersionTLS13,Certificates:[]tls.Certificate{{Certificate:[][]byte{der},PrivateKey:key}}},
        Handler:http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){if r.URL.Path!="/uplink"{w.WriteHeader(404);return};deliveries.Add(1);fmt.Fprint(w,"uplink-ok")})}
    go origin.ServeTLS(listener,"","");defer origin.Close()
    for _,name:=range []string{"REALITY","Hysteria 2"}{
        t.Run(name,func(t *testing.T){
            secret:=make([]byte,32);if _,err:=rand.Read(secret);err!=nil{t.Fatal(err)}
            fixture:=map[string]any{"protocol":name,"host":host,"pin":fingerprint,"target":targetPort}
            if name=="REALITY" {
                sock,err:=net.Listen("tcp4",host+":0");if err!=nil{t.Fatal(err)}
                port:=sock.Addr().(*net.TCPAddr).Port;sock.Close()
                id:=fmt.Sprintf("%x-%x-4%s-8%s-%x",secret[:4],secret[4:6],hex.EncodeToString(secret[6:8])[1:],hex.EncodeToString(secret[8:10])[1:],secret[10:16])
                reality,err:=ecdh.X25519().GenerateKey(rand.Reader);if err!=nil{t.Fatal(err)}
                settings:=map[string]any{"target":listener.Addr().String(),"serverNames":[]string{"fixture.local"},"privateKey":base64.RawURLEncoding.EncodeToString(reality.Bytes()),"shortIds":[]string{"0123456789abcdef"}}
                inbound:=map[string]any{"listen":host,"port":port,"protocol":"vless","settings":map[string]any{"decryption":"none","clients":[]any{map[string]any{"id":id,"flow":"xtls-rprx-vision"}}},"streamSettings":map[string]any{"network":"raw","security":"reality","realitySettings":settings}}
                allow:=map[string]any{"action":"allow","network":"tcp","ip":[]string{"127.0.0.1/32"},"port":targetPort}
                server:=map[string]any{"log":map[string]any{"loglevel":"error"},"inbounds":[]any{inbound},"outbounds":[]any{map[string]any{"protocol":"freedom","settings":map[string]any{"redirect":listener.Addr().String(),"finalRules":[]any{allow}}}}}
                data,err:=json.Marshal(server);if err!=nil{t.Fatal(err)}
                path:=filepath.Join(t.TempDir(),"fixture.json")
                if err=os.WriteFile(path,data,0600);err!=nil{t.Fatal(err)}
                xray:=exec.Command(os.Getenv("PERSONAL_XRAY"),"run","-c",path)
                xray.Stdout=os.Stdout;xray.Stderr=os.Stderr
                if err=xray.Start();err!=nil{t.Fatal(err)}
                defer func(){xray.Process.Kill();xray.Wait()}()
                limit:=time.Now().Add(10*time.Second)
                for closed.Load()<6 {if time.Now().After(limit){t.Fatal("Xray target preparation")};time.Sleep(20*time.Millisecond)}
                fixture["port"]=port;fixture["uuid"]=id;fixture["publicKey"]=base64.RawURLEncoding.EncodeToString(reality.PublicKey().Bytes())
            }else{
                sock,err:=net.ListenPacket("udp4",host+":0");if err!=nil{t.Fatal(err)}
                port:=sock.LocalAddr().(*net.UDPAddr).Port;sock.Close()
                password:=hex.EncodeToString(secret)
                inbound:=map[string]any{"type":"hysteria2","listen":host,"listen_port":port,"users":[]any{map[string]any{"password":password}},"tls":map[string]any{"enabled":true,"certificate":[]string{certPEM},"key":[]string{keyPEM}}}
                route:=map[string]any{"rules":[]any{map[string]any{"ip_cidr":[]string{"127.0.0.1/32"},"network":"tcp","port":targetPort,"action":"route","outbound":"target"},map[string]any{"action":"reject"}}}
                data,err:=json.Marshal(map[string]any{"inbounds":[]any{inbound},"outbounds":[]any{map[string]any{"type":"direct","tag":"target"}},"route":route,"log":map[string]any{"disabled":true}});if err!=nil{t.Fatal(err)}
                ctx:=baseContext(nil); options,err:=parseConfig(ctx,string(data));if err!=nil{t.Fatal(err)}
                server,err:=box.New(box.Options{Context:ctx,Options:options});if err!=nil{t.Fatal(err)}
                if err=server.Start();err!=nil{t.Fatal(err)};defer server.Close()
                fixture["port"]=port;fixture["auth"]=password
            }
            before:=deliveries.Load()
            ctx,cancel:=context.WithTimeout(context.Background(),90*time.Second);defer cancel()
            cmd:=exec.CommandContext(ctx,os.Getenv("PVN_GUARD"),"uplink")
            input,err:=json.Marshal(fixture);if err!=nil{t.Fatal(err)}
            cmd.Stdin=bytes.NewReader(input);cmd.Stdout=os.Stdout;cmd.Stderr=os.Stderr
            if err=cmd.Run();err!=nil{t.Fatal(err)}
            if deliveries.Load()-before!=2{t.Fatal("Expected two authenticated HTTPS requests through the installed Wintun service")}
        })
    }
}
