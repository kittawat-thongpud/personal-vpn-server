"""Paired repeats of the two adjacent cells around the grid-1-0-0 integrity failure."""
import sys

from phase1_lab import check, isolate, lab, metadata, save
from phase1_mixed import Stream, trial


def main(mode):
    cpu=isolate()
    doc=dict(**metadata(),mode=mode,rows=[])
    with lab(cpu,20,Stream) as b:
        for rep in range(10):
            for n,j,cap in [(20,5,50),(2,20,500)]:
                try:
                    row=trial(b,[1]*n,30,j,0,cap,10)
                    row['integrity']='ok'
                except RuntimeError as ex:
                    if not str(ex).startswith('UDP content mismatch '):
                        raise
                    print(str(ex),flush=True)
                    row=dict(n=n,integrity=str(ex))
                doc['rows'].append(row)
                save(mode,doc)
    check(all(r['integrity']=='ok' for r in doc['rows']),'invalid reply in UDP repeats')


if __name__=='__main__':
    main(sys.argv[1])
