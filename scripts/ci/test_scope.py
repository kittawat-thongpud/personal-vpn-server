from pathlib import Path
import re
import unittest
from scope import BRANCH, ROLES, select, verdict


class Admission(unittest.TestCase):
    def test_scope(self):
        dev = "1.0.0-dev.1"
        self.assertEqual(select("push", BRANCH, dev, "reforge(p1): server", ["vpnctl.py"]),
                         {"p1-baseline","p1-server-unit","p1-server-integration"})
        self.assertEqual(select("pull_request", BRANCH, dev, "change", ["client/release/publish.py"]),
                         {"p1-baseline","p1-release-policy"})
        for phase in range(1,5):
            self.assertEqual(select("push", BRANCH, dev, f"reforge(p{phase}): gate {phase}", []), ROLES)
        for event,version in [("workflow_dispatch",dev),("push","1.0.0"),("push","1.0.1"),("push","1.0.2"),("push","1.0.3"),("push","1.0.4")]:
            self.assertEqual(select(event,BRANCH,version,"",[]),ROLES)
        self.assertEqual(select("push","codex/production-105","1.0.5","",[]),ROLES)
        self.assertEqual(select("push","codex/smart-recovery-106","1.0.6","",[]),ROLES)
        for event,version in [("pull_request","1.0.6"),("push","1.0.5"),("push","1.0.6-rc.1")]:
            with self.assertRaises(ValueError):
                select(event,"codex/smart-recovery-106",version,"",[])
        for event,version in [("pull_request","1.0.5"),("push","1.0.5-rc.1"),("push","1.0.6")]:
            with self.assertRaises(ValueError):
                select(event,"codex/production-105",version,"",[])
        with self.assertRaises(ValueError):
            select("push","main",dev,"",[])
        self.assertNotIn("p3-android-uid",select("push",BRANCH,dev,"reforge(p3): Windows",["client/windows/app/Model.cs"]))
        for recipe in ("client/windows/build-tun-core.ps1", "client/windows/package.ps1"):
            self.assertTrue({"p2-platform-unit","p2-windows-runtime"} <= select("push",BRANCH,dev,"reforge(p3): packaging",[recipe]))
        guard = select("push",BRANCH,dev,"reforge(p2): guard",["client/windows/guard-test/Program.cs"])
        self.assertIn("p2-platform-unit",guard)
        self.assertFalse(guard & {"p1-android-abi","p2-leak-cancel","p2-windows-runtime"})
        self.assertIn("p2-windows-runtime",select("push",BRANCH,dev,"reforge(p2): build",["client/windows/build-tun-core.ps1"]))

    def test_jobs_match_trigger_and_secret_boundary(self):
        yaml = Path(".github/workflows/peregrine-ci.yml").read_text(encoding="utf8")
        ids = re.findall(r"^  (p[1-4]-[a-z-]+):$",yaml,re.M)
        self.assertEqual(set(ids), ROLES)
        self.assertEqual(len(ids),24)
        self.assertNotIn("pull_request_target",yaml)
        self.assertNotIn("write-all",yaml)
        self.assertNotIn("contents: write",yaml)
        self.assertNotIn("continue-on-error",yaml)
        for step in yaml.split("      - "):
            if "secrets." in step:
                self.assertIn("if: github.event_name == 'push' && (github.ref == 'refs/heads/reforge/v1-peregrine' || github.ref == 'refs/heads/codex/production-105' || github.ref == 'refs/heads/codex/smart-recovery-106')",step)
        for role in ROLES - {"p1-baseline"}:
            self.assertIn("contains(fromJSON(needs.p1-baseline.outputs.jobs), '"+role+"')",yaml.split("  "+role+":\n")[1].split("    runs-on:")[0])

    def test_production_matrix_job_names(self):
        from qualified_images import COMPAT
        # The Actions jobs API includes matrix values even for a single version.
        self.assertEqual(COMPAT, {
            "arm64", "native", "build (1.0.5)",
            "android14 (1.0.5, portal)", "android14 (1.0.5, iplogin)",
            "android14 (1.0.5, dual)", "android14 (1.0.5, renewal)",
            "android14 (1.0.5, mobility)",
        })

    def test_promotion_requires_matched_gates(self):
        from qualified_images import COMPAT, admit
        for name, roles in [("peregrine-ci.yml",ROLES), ("production-compat.yml",COMPAT)]:
            sha="a"*40
            run=dict(event="push",head_sha=sha,head_branch="codex/production-105",
                     path=".github/workflows/"+name,conclusion="success")
            jobs=[dict(name=n,head_sha=sha,conclusion="success") for n in roles]
            admit(run,jobs,name,roles,sha)
            for invalid in [jobs[1:], jobs+[jobs[0]], [dict(jobs[0],name="build")]+jobs[1:],
                            [dict(jobs[0],head_sha="b"*40)]+jobs[1:],
                            [dict(jobs[0],conclusion="skipped")]+jobs[1:]]:
                with self.assertRaises(ValueError):
                    admit(run,invalid,name,roles,sha)
            with self.assertRaises(ValueError):
                admit(dict(run,event="pull_request"),jobs,name,roles,sha)

    def test_gate_requires_exact_jobs_on_same_sha(self):
        jobs = [dict(name=n,head_sha="a"*40,conclusion="success") for n in ROLES]
        self.assertTrue(verdict(jobs,"a"*40))
        self.assertFalse(verdict(jobs,"b"*40))
        self.assertFalse(verdict(jobs[1:],"a"*40))
        for result in ("skipped","cancelled","failure",None):
            jobs[0]["conclusion"]=result
            self.assertFalse(verdict(jobs,"a"*40))


if __name__ == "__main__":
    unittest.main()
