"""Fail closed when Compose points at another deployment or hides the bind mount."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import deployment


class DeploymentTests(unittest.TestCase):
    def test_restart_partial_and_inactive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "compose.yaml").touch()
            before = {"xray":"1", "hysteria":"1"}
            with patch.object(deployment, "run", return_value="xray hysteria"), patch.object(
                    deployment, "inspect_services", side_effect=[before, {"xray":"2","hysteria":"1"}]):
                with self.assertRaisesRegex(ValueError, "hysteria"):
                    deployment.restart_active(root)
            with patch.object(deployment, "run", return_value="xray") as run, patch.object(
                    deployment, "inspect_services", side_effect=[{"xray":"1"},{"xray":"2"}]):
                deployment.restart_active(root)
                self.assertEqual(run.call_args.args[0][-2:], ["restart","xray"])

    def test_wrong_or_writable_mount_prevents_any_container_start(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "compose.yaml").touch()
            mount = {"type": "bind", "source": str(root / "runtime"),
                     "target": "/etc/vpn", "read_only": True}
            valid = {"services": {name: {"user": deployment.identity(name), "volumes": [dict(mount, source=str(root / "runtime" / name))]}
                                   for name in ("xray", "hysteria")}}
            for name in ("xray", "hysteria"):
                for change in ({"source": str(root / "other-runtime")},
                               {"read_only": False}, {"type": "volume"}):
                    with self.subTest(service=name, change=change):
                        document = copy.deepcopy(valid)
                        document["services"][name]["volumes"][0].update(change)
                        with patch.object(deployment, "run", return_value=json.dumps(document)) as run:
                            with self.assertRaises(ValueError):
                                deployment.start(root)
                            # Only Compose normalization ran; image/container actions never ran.
                            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
