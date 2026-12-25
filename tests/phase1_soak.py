"""Long lived authenticated sessions with periodic probes and bounded reports."""
import contextlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from phase1_lab import (TICK, NAMES, check, connect, isolate, lab, metadata,
                        millis, probe, request, save, shape, summary, usage_delta)


class Persistent:
    def __init__(self, port, tcp):
        self.port, self.tcp, self.sock = port, tcp, None
        self.opens = 0

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def echo(self):
        start = TICK()
        try:
            fresh = self.sock is None
            if fresh:
                self.sock = connect(self.port, self.tcp)
                self.sock.settimeout(3)
                self.opens += 1
            request(self.sock, fresh, 16384)
            return millis(start)
        except OSError:
            self.close()
            return None

    def new_stream(self):
        try:
            return probe(self.port, self.tcp)
        except OSError:
            return None


def main(minutes):
    check(minutes in (15, 350), 'unknown duration')
    cpu = isolate()
    doc = dict(**metadata(), minutes=minutes, users=10, samples=[], complete=False)
    with (lab(cpu, 10) as b, shape(b), contextlib.ExitStack() as stack,
          ThreadPoolExecutor(max_workers=10) as pool):
        clients = [stack.enter_context(contextlib.closing(Persistent(
            b.launch(b.config(j%2,j)), b.tcp))) for j in range(10)]
        initial = list(pool.map(Persistent.echo, clients))
        check(all(x and x>80 for x in initial), 'startup checks')
        doc['initial_ms'] = initial
        start = TICK()
        for minute in range(minutes):
            usage = b.usage()
            samples, opens = [], []
            for t in range(12):
                deadline = start+minute*60+t*5
                time.sleep(max(0, deadline-TICK()))
                samples.append(list(pool.map(Persistent.echo,clients)))
                if t == 0:
                    opens = list(pool.map(Persistent.new_stream,clients))
            time.sleep(max(0, start+60*(minute+1)-TICK()))
            b.verify()
            row = dict(minute=minute+1, elapsed_s=round(TICK()-start,2), **usage_delta(usage,b.usage()))
            for i, key in enumerate(NAMES):
                values = [x for batch in samples for x in batch[i::2] if x is not None]
                row[key] = dict(echo=summary(values), misses=60-len(values), new_ms=opens[i::2],
                                extra_opens=sum(c.opens-1 for c in clients[i::2]))
            doc['samples'].append(row)
            doc['complete'] = minute+1 == minutes
            save('soak-'+str(minutes),doc)
            if (minute+1)%5 == 0 or minute == 0:
                print('minute', minute+1,'memory MiB',row['mem_mib'],'fd',row['fd'],
                      'CPU',row['server_cpu'],[row[n]['misses'] for n in NAMES],flush=True)
    print('Measured',doc['samples'][-1]['elapsed_s'],'seconds',flush=True)


if __name__=='__main__':
    main(int(sys.argv[1]))
