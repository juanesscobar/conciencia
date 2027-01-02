"""Conciencia Connect foundation (v0.7.0b1): local device identity + local scheduler tables."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, Uuid

from app.database import Base


class LocalDevice(Base):
    __tablename__ = "local_devices"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    name = Column(String(120), nullable=False, default="this-device")
    fingerprint = Column(String(64), nullable=False, index=True)
    secret_hash = Column(String(64), nullable=False)  # sha256 of the local device key; the key is never exported
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    last_seen_at = Column(DateTime, nullable=True)


class Schedule(Base):
    __tablename__ = "schedules"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    name = Column(String(160), nullable=False)
    kind = Column(String(40), nullable=False, default="workspace.maintenance")
    interval_minutes = Column(Integer, nullable=False, default=60)
    enabled = Column(Boolean, nullable=False, default=True)
    paused = Column(Boolean, nullable=False, default=False)
    root_ref = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_run_at = Column(DateTime, nullable=True)
    next_run_at = Column(DateTime, nullable=True)


class ScheduleRun(Base):
    __tablename__ = "schedule_runs"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    schedule_id = Column(Uuid, nullable=False, index=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), default="running")
    period_key = Column(String(120), nullable=True)  # idempotency key per schedule period
    stats = Column(JSON, default=dict)
