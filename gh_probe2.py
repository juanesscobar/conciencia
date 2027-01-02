import json
import urllib.request

HDRS = {"Accept": "application/vnd.github+json", "User-Agent": "conciencia-dev"}
base = "https://api.github.com/repos/juanesscobar/mission-control"


def get(url):
    req = urllib.request.Request(url, headers=HDRS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read()


try:
    _, run_raw = get(f"{base}/actions/runs/53232246143")
    run = json.loads(run_raw)
    sha = run.get("head_sha")
    print("run", run.get("id"), "event=", run.get("event"), "conclusion=", run.get("conclusion"), "sha=", sha)
    print("head_commit:", (run.get("head_commit") or {}).get("message", "")[:120])
    _, jobs_raw = get(f"{base}/actions/runs/53232246143/jobs")
    jobs = json.loads(jobs_raw)["jobs"]
    for j in jobs:
        print("job:", j["name"], j["conclusion"], "id=", j["id"])
        for s in j.get("steps", []):
            if s.get("conclusion") == "failure":
                print("   failed step:", s["number"], s["name"])
    _, ck_raw = get(f"{base}/commits/{sha}/check-runs?per_page=60")
    for c in json.loads(ck_raw).get("check_runs", []):
        if c.get("conclusion") == "failure":
            print("FAILED CHECK:", c["name"], "id=", c["id"])
            try:
                _, ann_raw = get(f"{base}/check-runs/{c['id']}/annotations")
                for a in json.loads(ann_raw)[:14]:
                    print("  -", a.get("annotation_level"), a.get("start_line"), (a.get("message") or "")[:400])
            except Exception as exc:  # noqa: BLE001
                print("  ann error", exc)
except Exception as exc:  # noqa: BLE001
    print("ERR", type(exc).__name__, str(exc)[:400])
