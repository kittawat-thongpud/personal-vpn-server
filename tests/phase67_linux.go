// CI-only instrumentation, copied into the disposable Hysteria checkout.
package receivebudget

import (
    "encoding/json"
    "os"
    "runtime"
    "runtime/debug"
    "sync/atomic"
    "time"
)

// Per UDP forwarding session. 80 Mbps payload, no more than one ms of credit.
// The calling receive loop is serial. There is no second buffer or extra worker.
const credit = 10000
const nanosPerByte = 100

var rate = os.Getenv("PVPN_LAB_PACING") == "80"
var enabled = os.Getenv("PVPN_LAB_LOG") != ""
var packets, bytes, waits, waitNS atomic.Uint64

type Pacer struct { next time.Time }

func (p *Pacer) delay(now time.Time, size int) time.Duration {
    // Charge one packet at a time. A packet larger than the burst cap incurs
    // debt once rather than waiting forever for an impossible token count.
    floor := now.Add(-credit*nanosPerByte*time.Nanosecond)
    if p.next.Before(floor) { p.next = floor }
    p.next = p.next.Add(time.Duration(size)*nanosPerByte)
    if p.next.After(now) { return p.next.Sub(now) }
    return 0
}

func (p *Pacer) Before(size int) {
    if !enabled { return }
    packets.Add(1)
    bytes.Add(uint64(size))
    if !rate { return }
    now := time.Now()
    if pause := p.delay(now,size); pause>0 {
        waits.Add(1)
        time.Sleep(pause)
        waitNS.Add(uint64(time.Since(now)))
    }
}

func init() {
    if !enabled { return }
    log := os.Getenv("PVPN_LAB_LOG")
    heap := os.Getenv("PVPN_LAB_HEAP") == "1"
    output,err:=os.OpenFile(log,os.O_CREATE|os.O_EXCL|os.O_WRONLY,0600)
    if err!=nil { panic(err) }
    go func(){
        encoder:=json.NewEncoder(output)
        ticker:=time.NewTicker(time.Second)
        stage:=0
        for {
            if heap {
                if stage==0 {
                    if _,e:=os.Stat(log+".gc"); e==nil { runtime.GC(); stage=1 }
                } else if stage==1 {
                    if _,e:=os.Stat(log+".free"); e==nil { debug.FreeOSMemory(); stage=2 }
                }
            }
            row:=map[string]any{"ns":time.Now().UnixNano(),"stage":stage,"paced":rate,
                "packets":packets.Load(),"bytes":bytes.Load(),"waits":waits.Load(),"wait_ns":waitNS.Load()}
            if heap {
                var m runtime.MemStats
                runtime.ReadMemStats(&m)
                row["mem"]=[]uint64{m.HeapAlloc,m.HeapInuse,m.HeapIdle,m.HeapReleased,m.HeapSys,
                    m.HeapObjects,m.StackInuse,m.Sys,m.TotalAlloc,uint64(m.NumGC),
                    uint64(m.NumForcedGC),m.PauseTotalNs,uint64(runtime.NumGoroutine())}
            }
            if encoder.Encode(row)!=nil { panic("measurement write failed") }
            <-ticker.C
        }
    }()
}
