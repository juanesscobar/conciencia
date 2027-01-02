import json
import urllib.error
import urllib.request

HDRS = {"Accept": "application/vnd.github+json", "User-Agent": "conciencia-dev"}


def get(url):
    req = urllib.request.Request(url, headers=HDRS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read()


base = "https://api.github.com/repos/juanesscobar/mission-control"
try:
    _, run_raw = get(f"{base}/actions/runs/53227621106")
    run = json.loads(run_raw)
    sha = run.get("head_sha")
    print("run head_sha=", sha, "event=", run.get("event"), "conclusion=", run.get("conclusion"))
    _, ck_raw = get(f"{base}/commits/{sha}/check-runs?per_page=50")
    cks = json.loads(ck_raw)
    for c in cks.get("check_runs", []):
        print("check:", c["name"], c["conclusion"], "id=", c["id"])
        out = c.get("output") or {}
        print("  title:", (out.get("title") or "")[:200])
        print("  summary:", (out.get("summary") or "")[:500])
        if c.get("conclusion") == "failure":
            try:
                _, ann_raw = get(f"{base}/check-runs/{c['id']}/annotations")
                anns = json.loads(ann_raw)
                print("  annotations:", len(anns))
                for a in anns[:10]:
                    print("   -", a.get("annotation_level"), a.get("path"), a.get("start_line"), (a.get("message") or "")[:300])
            except urllib.error.HTTPError as exc:
                print("  ann_http", exc.code)
except Exception as exc:
    print("ERR", type(exc).__name__, str(exc)[:400])
