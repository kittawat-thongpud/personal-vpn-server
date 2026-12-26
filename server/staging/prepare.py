"""Prepare only a clean Hysteria 2.13.0 source checkout for a Linux staging build."""
from pathlib import Path
import shutil
import subprocess
import sys

REV="ca8fbd874fd6ca82413948de6dc5924405e103e1"


def prepare(root):
    def git(*args):
        return subprocess.check_output(['git','-C',root,*args],text=True).strip()
    if git('rev-parse','HEAD')!=REV or git('status','--porcelain'):
        raise ValueError('expected clean pinned checkout')
    writes={}
    for rel,n in [('core/server/config.go',1),('extras/outbounds/ob_direct.go',3),
                  ('core/server/server.go',0)]:
        path=root/rel
        text=path.read_text()
        if text.count('net.ListenUDP(')!=n or text.count('import (')!=1:
            raise ValueError(rel)
        text=text.replace('import (','import (\n\t"github.com/apernet/hysteria/core/v2/receivebudget"')
        if n:
            text=text.replace('net.ListenUDP(', 'receivebudget.Forward(')
        else:
            anchor='listener, err := tr.Listen(tlsConfig, quicConfig)'
            if text.count(anchor)!=1:
                raise ValueError(rel)
            text=text.replace(anchor,anchor+'''
	if err == nil {
		err = receivebudget.Listener(config.Conn)
		if err != nil {
			_ = listener.Close()
		}
	}''')
        writes[path]=text
    dest=root/'core/receivebudget'
    dest.mkdir()
    for name in ['budget_linux.go','budget_linux_test.go']:
        shutil.copyfile(Path(__file__).with_name(name),dest/name)
    for path,text in writes.items():
        path.write_text(text,newline='\n')


if __name__=='__main__':
    prepare(Path(sys.argv[1]))
