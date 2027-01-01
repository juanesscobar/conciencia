"""Local device identity for Conciencia Connect (H1, local-only; no accounts, no network)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime

from sqlalchemy.orm import Session


def _iso(value):
    return value.isoformat() if value else None


def _dict(dev, created: bool = False) -> dict:
    return {"id": str(dev.id), "name": dev.name, "fingerprint": dev.fingerprint,
            "created_at": _iso(dev.created_at), "last_seen_at": _iso(dev.last_seen_at),
            "revoked_at": _iso(dev.revoked_at), "active": dev.revoked_at is None, "created": created}


def ensure_device(db: Session, name: str | None = None) -> dict:
    """Return the active local device, creating one (device key + fingerprint) if none exists."""
    from app.models.connect import LocalDevice

    active = (db.query(LocalDevice).filter(LocalDevice.revoked_at.is_(None))
              .order_by(LocalDevice.created_at.desc()).first())
    if active is not None:
        active.last_seen_at = datetime.utcnow()
        db.commit()
        return _dict(active)
    key = secrets.token_bytes(32)
    device = LocalDevice(
        name=(name or "this-device")[:120],
        fingerprint=hashlib.sha256(b"conciencia-device:" + key).hexdigest()[:32],
        secret_hash=hashlib.sha256(key).hexdigest(),
        last_seen_at=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return _dict(device, created=True)


def list_devices(db: Session, include_revoked: bool = False) -> list[dict]:
    from app.models.connect import LocalDevice

    q = db.query(LocalDevice)
    if not include_revoked:
        q = q.filter(LocalDevice.revoked_at.is_(None))
    return [_dict(d) for d in q.order_by(LocalDevice.created_at.desc()).all()]


def revoke_device(db: Session, ref: str | None = None) -> dict:
    """Local disconnect: revoke the device (by id prefix) or the active one."""
    from app.models.connect import LocalDevice

    q = db.query(LocalDevice).filter(LocalDevice.revoked_at.is_(None))
    dev = None
    if ref:
        for cand in q.all():
            if str(cand.id).startswith(ref) or cand.fingerprint.startswith(ref):
                dev = cand
                break
    else:
        dev = q.order_by(LocalDevice.created_at.desc()).first()
    if dev is None:
        raise ValueError("no active local device to revoke")
    dev.revoked_at = datetime.utcnow()
    db.commit()
    return _dict(dev)
