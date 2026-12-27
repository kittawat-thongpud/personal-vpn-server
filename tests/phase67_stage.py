"""Add the pacer only to the pinned test checkout, after Phase 6.6 setup."""
from pathlib import Path
import shutil
import sys

core=Path(sys.argv[1])/'core'
src=core/'server/udp.go'
text=src.read_text()
for point,modified in [
    ('import (','import (\n\t"github.com/apernet/hysteria/core/v2/receivebudget"'),
    ('func (e *udpSessionEntry) receiveLoop() {',
     'func (e *udpSessionEntry) receiveLoop() {\n\tvar pacing receivebudget.Pacer'),
    ('err = sendMessageAutoFrag(e.IO, msgBuf, msg)',
     'pacing.Before(udpN)\n\t\terr = sendMessageAutoFrag(e.IO, msgBuf, msg)')]:
    if text.count(point)!=1:
        raise RuntimeError('unexpected staging source')
    text=text.replace(point,modified)
src.write_text(text,newline='\n')
for f in ('phase67_linux.go','phase67_linux_test.go'):
    shutil.copyfile(Path(__file__).with_name(f),core/'receivebudget'/f)
