"""Read-only Linux socket metrics. Run in one service network namespace.

Output contains no addresses, devices, peer IDs, socket IDs or process names.
Only the port supplied by the operator is considered the encrypted listener.
"""
import argparse
import json
import math
import re
import statistics
import subprocess
import time


def read(*args):
    return subprocess.check_output(['ss',*args],text=True,timeout=4)


def counter(line,pattern):
    match=re.search(pattern,line)
    return int(match[1]) if match else 0


def identity(line):
    match=re.search(r'\bino:(\d+)\s+sk:([0-9a-fA-F]+)',line)
    return match.groups() if match and int(match[1]) and int(match[2],16) else None


def udp_snapshot(listener,verified=None):
    result={}
    unknown=0
    for line in read('-HuanmeO').splitlines():
        parts=line.split()
        if parts and not parts[0].isdigit():
            parts=parts[1:]
        if len(parts)<4:
            unknown+=1
            continue
        port=parts[2].rsplit(':',1)[-1]
        key=identity(line)
        buf=re.search(r'skmem:\(r\d+,rb(\d+),[^)]*,d(\d+)\)',line)
        if not key or not port.isdigit() or not buf:
            unknown+=1
            continue
        port=int(port)
        # "forward" requires an exact fixture mapping. In production a
        # transient resolver or another socket can also use a high port.
        group='listener' if port==listener else 'forward' if verified and port in verified else 'other'
        result[key]=(group,int(buf[1]),int(buf[2]))
    return result,unknown


def udp_delta(before,after):
    a,missing_before=before
    b,missing_after=after
    out=dict(closed=len(a.keys()-b.keys()),opened=len(b.keys()-a.keys()),
             untracked=missing_before+missing_after,resets=0)
    for group in ['listener','forward','other']:
        current=[size for role,size,_ in b.values() if role==group]
        dropped=matched=0
        for key in a.keys() & b.keys():
            if b[key][0]!=group:
                continue
            if a[key][0]!=group or b[key][2]<a[key][2]:
                out['resets']+=1
                continue
            dropped+=b[key][2]-a[key][2]
            matched+=1
        out[group]=dict(open=len(current),matched=matched,drops=dropped,
                        rb_min=min(current,default=None),rb_max=max(current,default=None))
    return out


def tcp_snapshot(port):
    return tcp_parse(read('-HntieO','state','established','sport','=',':'+str(port)))


def tcp_parse(output):
    data={}
    skipped=0
    for line in output.splitlines():
        key=identity(line)
        rtt=re.search(r'\brtt:([\d.]+)/',line)
        # iproute2 ss omits each zero-valued last-data timer. Require
        # actual TCP_INFO counters before interpreting a missing timer as 0.
        gaps=[counter(line,r'\blast'+side+r':(\d+)') for side in ('snd','rcv')]
        if not key or not rtt or not re.search(r'\bsegs_out:\d+',line):
            skipped+=1
            continue
        data[key]=(float(rtt[1]),min(gaps),counter(line,r'\bretrans:\d+/(\d+)'),
                   counter(line,r'\bsegs_out:(\d+)'))
    return data,skipped


def tcp_delta(before,after):
    a,ma=before
    b,mb=after
    result=dict(opened=len(b.keys()-a.keys()),closed=len(a.keys()-b.keys()),
                untracked=ma+mb,resets=0,retrans=0,out=0)
    for key in a.keys() & b.keys():
        rx=b[key][2]-a[key][2]
        tx=b[key][3]-a[key][3]
        if min(rx,tx)<0:
            result['resets']+=1
            continue
        result['retrans']+=rx
        result['out']+=tx
    result['retrans_per_100_out']=round(result['retrans']*100/result['out'],4) if result['out'] else None
    for label in ['all','active','idle']:
        values=sorted(rtt for rtt,gap,_,_ in b.values() if label=='all' or (gap<=5000)==(label=='active'))
        result[label]=dict(n=len(values),p50=round(statistics.median(values),3) if values else None,
                           p95=values[math.ceil(.95*len(values))-1] if values else None)
    return result


def assess(history):
    """Advisory only. A missing payload observation differs from a failed challenge."""
    if len(history)<3:
        return 'unknown'
    last=history[-3:]
    payload=[ok for tick in last for ok in tick['apps'] if ok is not None]
    healthy=any(any(tick['monitors']) for tick in last)
    if not payload:
        return 'no_recent_payload' if healthy else 'unknown'
    if not any(payload):
        return 'unavailable'
    if not all(payload):
        return 'partial'
    return 'ok' if healthy else 'observer_fault'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=443)
    parser.add_argument('--samples',type=int,default=12)
    parser.add_argument('--seconds',type=int,default=5)
    args=parser.parse_args()
    if not 0<args.port<65536 or not 1<=args.samples<=3600 or not 1<=args.seconds<=300:
        parser.error('invalid sampling limit')
    prev_udp,prev_tcp=udp_snapshot(args.port),tcp_snapshot(args.port)
    start=time.monotonic()
    for _ in range(args.samples):
        time.sleep(args.seconds)
        udp,tcp=udp_snapshot(args.port),tcp_snapshot(args.port)
        end=time.monotonic()
        print(json.dumps(dict(elapsed_ms=round(1000*(end-start)),udp=udp_delta(prev_udp,udp),
                              tcp=tcp_delta(prev_tcp,tcp))),flush=True)
        prev_udp,prev_tcp,start=udp,tcp,end


if __name__=='__main__':
    main()
