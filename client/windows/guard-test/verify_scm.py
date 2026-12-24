"""Assert the hosted service's SCM trace, including the two forced exits."""
from pathlib import Path
import json
import re
import sys


def verify(lines):
    cfg = json.loads((Path(__file__).resolve().parents[3] / 'spec/runtime_registry.json').read_text())
    start = cfg["adapter_ready_timeout_ms"]
    stop = cfg["service_stop_timeout_ms"]
    sessions = []
    for line in lines:
        m = re.search(r"pid=(\d+) ((?:status|control)=.+)$", line.strip())
        if not m:
            continue
        pid, event = m.groups()
        if event.startswith("status=2 "):
            sessions.append((pid, []))
        if not sessions or sessions[-1][0] != pid:
            raise RuntimeError("Unexpected SCM process transition")
        if not event.startswith("control=4 "):
            sessions[-1][1].append(event)

    # Initial Verifying loss, Paused loss, clean idle stop, owner ACL test.
    if len(sessions) != 4:
        raise RuntimeError(f"Expected four service lifetimes, found {len(sessions)}")
    for index, (pid, events) in enumerate(sessions):
        if events.pop(0) != f"status=2 accepted=0 checkpoint=1 hint={start} exit=0":
            raise RuntimeError("StartPending status or deadline mismatch")
        if index >= 2:
            expected = ["control=1 previous=4 retained=False"]
            expected += [f"status=3 accepted=0 checkpoint={i} hint={stop} exit=0" for i in (1, 2, 3)]
            expected += ["status=1 accepted=0 checkpoint=0 hint=0 exit=0"]
            if events[-len(expected):] != expected:
                raise RuntimeError("Missing SCM STOP or incorrect final checkpoints")
            del events[-len(expected):]
        reset = "control=128 previous=4 retained=True"
        if events.count(reset) != int(index == 2):
            raise RuntimeError("Unexpected administrative reset")
        running = [f"status=4 accepted={mask} checkpoint=0 hint=0 exit=0" for mask in (4, 5)]
        if any(e not in running and e != reset for e in events):
            raise RuntimeError("Uncommanded SCM stop or invalid running status")
        if not events or events[-1] != running[int(index >= 2)]:
            raise RuntimeError("Unexpected final control mask")
        print("SCM lifecycle", pid, "protected crash" if index < 2 else "clean command stop")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).read_text(encoding="utf-8-sig").splitlines())
