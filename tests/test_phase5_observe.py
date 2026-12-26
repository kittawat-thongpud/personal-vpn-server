"""Privacy, socket-lifetime and monitor controls. No network required."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import observe as obs


class ObserverTests(unittest.TestCase):
    def test_hot_tcp_timers_omitted_when_zero(self):
        # https://github.com/iproute2/iproute2/blob/main/misc/ss.c#L2538-L2543
        def line(i,timers):
            return f"ino:{i} sk:abc{i} bbr rtt:112.625/1 segs_out:101 {timers} retrans:0/1"
        samples=[line(1,"lastrcv:9000"),line(2,"lastsnd:12000"),line(3,""),
                 line(4,"lastsnd:5001 lastrcv:6000"),line(5,"lastsnd:5000 lastrcv:6000")]
        rows=obs.tcp_parse("\n".join(samples+["ino:8 sk:9 bbr rtt:100/1"]))
        self.assertEqual(rows[1],1)
        metrics=obs.tcp_delta(({},0),rows)
        self.assertEqual(metrics['active']['n'],4)
        self.assertEqual(metrics['idle']['n'],1)
        self.assertIsNone(metrics['retrans_per_100_out'])

    def test_tcp_lifetime(self):
        start=({('1','a'):(112,5,0,10),('2','b'):(8,2,0,100)},0)
        end=({('1','a'):(110,3,2,30),('2','b'):(10,6,0,50),('2','c'):(1,0,5,50)},0)
        stats=obs.tcp_delta(start,end)
        self.assertEqual((stats['resets'],stats['opened'],stats['retrans'],stats['out']),(1,1,2,20))
        self.assertEqual(stats['retrans_per_100_out'],10)

    def test_reused_udp_port_hidden_and_unattributed(self):
        def line(ino,cookie,port,count):
            return (f"UNCONN 0 0 192.0.2.10:{port} 0.0.0.0:* ino:{ino} sk:{cookie} "
                    f"skmem:(r0,rb212992,t0,tb212992,f0,w0,o0,bl0,d{count})")
        first=[line(1,'abc',443,5),line(2,'def',24680,2),line(4,'bed',40000,10)]
        second=[line(1,'abc',443,9),line(2,'aaa',24680,250),line(4,'bed',40000,1),'truncated']
        with patch.object(obs,'read',side_effect=['\n'.join(s) for s in (first,second)]):
            metrics=obs.udp_delta(obs.udp_snapshot(443),obs.udp_snapshot(443))
        self.assertEqual([metrics[k] for k in ['closed','opened','untracked','resets']],[1,1,1,1])
        self.assertEqual(metrics['listener']['drops'],4)
        self.assertEqual(metrics['other']['drops'],0)
        self.assertEqual(metrics['forward']['open'],0)
        for text in ['192.0.2.10','24680','abc','def']:
            self.assertNotIn(text,json.dumps(metrics))

    def test_silence_is_unknown_and_recovery_is_advisory(self):
        tick=dict(apps=[None,None],monitors=[False]*3)
        self.assertEqual(obs.assess([tick]*2),'unknown')
        self.assertEqual(obs.assess([tick]*3),'unknown')
        self.assertEqual(obs.assess([tick,tick,dict(tick,apps=[True,True])]),'observer_fault')
        self.assertEqual(obs.assess([dict(tick,apps=[True,False])]*3),'partial')
        self.assertEqual(obs.assess([dict(tick,apps=[False,False],monitors=[True]*3)]*3),'unavailable')


if __name__=='__main__':
    unittest.main()
