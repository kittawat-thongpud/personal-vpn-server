package receivebudget

import (
    "testing"
    "time"
)

func TestPacingBudget(t *testing.T) {
    var p Pacer
    now:=time.Unix(100,0)
    for i:=0;i<10;i++ {
        if p.delay(now,1000)!=0 { t.Fatal("initial credit") }
    }
    if p.delay(now,1000)!=100*time.Microsecond { t.Fatal("rate") }
    if p.delay(now.Add(time.Second),10000)!=0 { t.Fatal("refill") }
    if p.delay(now.Add(time.Second),1000)!=100*time.Microsecond { t.Fatal("credit cap") }
}
