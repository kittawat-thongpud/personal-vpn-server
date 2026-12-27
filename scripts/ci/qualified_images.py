"""Require both complete test suites on the release SHA before registry writes."""
import json
import os
from pathlib import Path
import subprocess
from scope import ROLES

COMPAT = {"native", "build (1.0.5)", "arm64"} | {
    "android14 (1.0.5, " + name + ")" for name in ("portal","iplogin","dual","renewal","mobility")
}


def admit(run, jobs, workflow, expected, sha):
    if (run["path"] != ".github/workflows/"+workflow or run["head_sha"] != sha or
            run["event"] != "push" or run["head_branch"] != "codex/production-105" or
            run["conclusion"] != "success" or len(jobs)!=len(expected) or
            {j["name"] for j in jobs} != expected or
            any(j["head_sha"] != sha or j["conclusion"] != "success" for j in jobs)):
        raise ValueError("Unqualified run for "+workflow)


def main():
    sha = os.environ["GITHUB_SHA"]
    if (Path("VERSION").read_text().strip() != "1.0.5" or
            subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()!=sha):
        raise ValueError("Wrong release")
    def api(path):
        return json.loads(subprocess.check_output(["gh","api","repos/{owner}/{repo}/actions/"+path]))
    for workflow, expected, arch in [("peregrine-ci.yml",ROLES,"amd64"),
                                      ("production-compat.yml",COMPAT,"arm64")]:
        info=api(f"workflows/{workflow}/runs?head_sha={sha}&branch=codex%2Fproduction-105&event=push")
        run=info["workflow_runs"][0]
        run_id=run["id"]
        attempt=run["run_attempt"]
        jobs=api(f"runs/{run_id}/attempts/{attempt}/jobs?per_page=100")
        admit(run,jobs["jobs"],workflow,expected,sha)
        if jobs["total_count"]!=len(expected):
            raise ValueError("unexpected job count")
        print("PASS",sha,run_id,len(expected),arch)
        subprocess.run(["gh","run","download",str(run_id),"-n",f"images-{arch}-{sha}-{attempt}","-D",arch],check=True)
        subprocess.run(["sha256sum","-c","SHA256SUMS"],cwd=arch,check=True)
        if (Path(arch)/"source").read_text().strip()!=sha:
            raise ValueError("Stale image")


if __name__=="__main__":
    main()
