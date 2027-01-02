"""Workspace registry (P0, Intelligent Workspace 2027).

Authorized roots + a rebuildable artifact index. The index is a derived cache:
`workspace_roots` is the authoritative list of folders the user explicitly
authorized; `workspace_artifacts` can be deleted and rebuilt at any time.
Nothing here scans outside an explicitly registered root.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text, Uuid

from app.database import Base


class WorkspaceRoot(Base):
    __tablename__ = "workspace_roots"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id = Column(Uuid, ForeignKey("projects.id"), nullable=True)
    label = Column(String(200), nullable=False)
    path = Column(String(1024), nullable=False)          # canonical absolute path
    kind = Column(String(20), default="folder", nullable=False)   # project | folder
    active = Column(Boolean, default=True, nullable=False)        # revoked roots keep history
    exclude_globs = Column(JSON, default=list)
    uid = Column(String(64), nullable=True)               # portable workspace identifier (Connect)
    policy = Column(String(20), default="local-only", nullable=False)  # local-only | connected | synchronized
    stats = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_scanned_at = Column(DateTime, nullable=True)


class WorkspaceArtifact(Base):
    __tablename__ = "workspace_artifacts"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    root_id = Column(Uuid, ForeignKey("workspace_roots.id"), nullable=False, index=True)
    rel_path = Column(String(1024), nullable=False)
    kind = Column(String(20), default="file", nullable=False)     # file | dir
    size = Column(Integer, default=0)
    mtime = Column(DateTime, nullable=True)
    sha256 = Column(String(64), nullable=True)
    language = Column(String(40), nullable=True)
    category = Column(String(40), nullable=True)                  # code|docs|config|test|data|other
    content_excerpt = Column(Text, nullable=True)                 # bounded excerpt (text files only)
    indexed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_workspace_artifacts_root_rel", "root_id", "rel_path", unique=True),
    )
