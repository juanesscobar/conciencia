"""Generate a CycloneDX 1.5 JSON SBOM for an installed conciencia-platform environment.

Usage (inside the environment you want to describe):
    python scripts/generate_sbom.py --output sbom.cdx.json [--lock backend/requirements-core.lock]

It reads installed distributions (importlib.metadata) and their license metadata;
no network access is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import uuid
from datetime import datetime, timezone
from importlib import metadata as md
from pathlib import Path

SELF = "conciencia-platform"


def _license_of(meta) -> str:
    lic = (meta.get("License") or "").strip()
    if lic and not lic.startswith("UNKNOWN"):
        return " ".join(lic.split())[:160]
    for c in meta.get_all("Classifier") or []:
        if c.startswith("License ::"):
            return c.split("::")[-1].strip()
    return "NOASSERTION"


def _purl(name: str, version: str) -> str:
    return f"pkg:pypi/{name.lower().replace('_', '-')}@{version}"


def build_sbom(only: set[str] | None = None) -> dict:
    comps = []
    for dist in md.distributions():
        meta = dist.metadata
        name = meta.get("Name")
        if not name:
            continue
        if only is not None and name.lower().replace("_", "-") not in only and name.lower() != SELF:
            continue
        comps.append({
            "type": "library",
            "bom-ref": _purl(name, dist.version),
            "name": name,
            "version": dist.version,
            "purl": _purl(name, dist.version),
            "licenses": [{"license": {"name": _license_of(meta)}}] if _license_of(meta) != "NOASSERTION" else [],
        })
    comps.sort(key=lambda c: c["name"].lower())
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "component": {
                "type": "application",
                "name": SELF,
                "version": md.version(SELF) if SELF in {d.metadata.get("Name", "").lower() for d in md.distributions()} else "unknown",
                "purl": _purl(SELF, "0.0.0"),
            },
            "properties": [
                {"name": "python", "value": platform.python_version()},
                {"name": "platform", "value": platform.platform()},
            ],
        },
        "components": comps,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="sbom.cdx.json")
    ap.add_argument("--lock", help="requirements lock file: restrict components to these names")
    args = ap.parse_args()

    only = None
    if args.lock:
        only = set()
        for line in Path(args.lock).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            only.add(line.split("==")[0].lower().replace("_", "-"))

    sbom = build_sbom(only)
    data = json.dumps(sbom, indent=2, ensure_ascii=False)
    Path(args.output).write_text(data + "\n", encoding="utf-8")
    print(f"sbom written: {args.output} ({len(sbom['components'])} components) sha256={hashlib.sha256(data.encode()).hexdigest()[:16]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
