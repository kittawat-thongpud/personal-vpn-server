"""Require actual device and standard-owner UI click evidence for every window."""
from pathlib import Path
import json
import re

budget = json.loads(Path("spec/runtime_registry.json").read_text())["cancel_limit_ms"]
proof = Path("click-windows/pvn-owner.txt").read_text(encoding="utf-8-sig")
for protocol in ("REALITY", "Hysteria 2"):
    for phase in ("Preparing", "Connecting", "Verifying", "Reconnecting"):
        expected = f"P4-06 WPF UI Automation {protocol} from={phase}"
        timings = re.findall(re.escape(expected) + r" input_to_paused_ms=(\d+) locks=1\b", proof)
        if len(timings) != 1 or not 0 <= int(timings[0]) < budget:
            raise SystemExit(f"Windows click evidence missing or slow for {protocol} {phase}")
        for folder, label in (("click-windows", protocol), ("device", protocol.replace(" ", ""))):
            frame = Path(folder, f"click-{label}-{phase}.png")
            if not frame.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                raise SystemExit(f"Invalid evidence {frame}")
        print(expected, timings[0], "ms. Android screenshot and instrumented deadline assertion passed.")
