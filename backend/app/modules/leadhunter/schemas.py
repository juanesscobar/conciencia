"""Pydantic schemas for Lead Hunter API."""

import json
import re
from datetime import datetime
from typing import List, Optional, Dict, Any
from enum import Enum

from pydantic import BaseModel, Field, EmailStr, field_validator


class LeadStatus(str, Enum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    PROPOSAL = "proposal"
    WON = "won"
    LOST = "lost"


class LeadCreate(BaseModel):
    company: str = Field(..., min_length=1, max_length=200)
    contact_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    source: str = "manual"
    industry: Optional[str] = None
    segment: Optional[str] = None
    region: Optional[str] = None
    status: LeadStatus = LeadStatus.NEW
    notes: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class LeadUpdate(BaseModel):
    company: Optional[str] = None
    contact_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    source: Optional[str] = None
    industry: Optional[str] = None
    segment: Optional[str] = None
    region: Optional[str] = None
    status: Optional[LeadStatus] = None
    score: Optional[int] = Field(None, ge=0, le=100)
    notes: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class LeadIntake(BaseModel):
    """Authenticated server-to-server webhook payload for lead capture.

    Backward compatible with legacy field names; optional consent/idempotency/
    locale/landing/need/attribution are additive (V2.4 hardening).
    """
    company: str = Field(..., min_length=1, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    email: Optional[EmailStr] = Field(default=None, max_length=254)
    phone: Optional[str] = Field(default=None, max_length=40)
    website: Optional[str] = Field(default=None, max_length=300)
    industry: Optional[str] = Field(default=None, max_length=120)
    segment: Optional[str] = Field(default=None, max_length=60)
    region: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=4000)
    metadata: Optional[Dict[str, Any]] = None
    # --- V2.4 hardening (additive) ---
    consent: Optional[bool] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=120)
    locale: Optional[str] = Field(default=None, max_length=16)
    landing: Optional[str] = Field(default=None, max_length=200)
    need: Optional[str] = Field(default=None, max_length=120)
    attribution: Optional[Dict[str, Any]] = None

    @field_validator(
        "company", "contact_name", "phone", "website", "industry", "segment",
        "region", "notes", "locale", "landing", "need", mode="before",
    )
    @classmethod
    def _strip(cls, v):
        if isinstance(v, str):
            return v.strip()
        return v

    @field_validator("email", mode="after")
    @classmethod
    def _normalize_email(cls, v):
        if v is None:
            return v
        return str(v).strip().lower()

    @field_validator("idempotency_key")
    @classmethod
    def _validate_idempotency_key(cls, v):
        if v is None:
            return v
        if not re.fullmatch(r"[A-Za-z0-9._-]{8,120}", v):
            raise ValueError("invalid idempotency_key")
        return v

    @field_validator("metadata", "attribution")
    @classmethod
    def _bound_json(cls, v):
        if v is None:
            return v
        if len(json.dumps(v, ensure_ascii=False).encode("utf-8")) > 8000:
            raise ValueError("metadata too large")
        return v


class LeadIntakeReceipt(BaseModel):
    """Minimal public receipt — no PII."""
    id: str
    receipt_id: str
    status: str
    duplicate: bool = False
    opportunity_id: Optional[str] = None


class LeadResponse(BaseModel):
    id: str
    company: str
    contact_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    source: str
    industry: Optional[str] = None
    segment: Optional[str] = None
    region: Optional[str] = None
    status: str
    score: int
    notes: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    online_presence: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    # --- Fase 4: ranking/scoring separados + data quality (aditivo) ---
    search_relevance: Optional[float] = None      # 0-100, dependiente de la query
    opportunity_score: Optional[int] = None       # 0-100, señales comerciales
    data_quality: Optional[int] = None            # 0-100, completitud+frescura+fuente
    reasons: Optional[List[str]] = None           # "Why this lead matches" (spec §34)


class LeadListResponse(BaseModel):
    items: List[LeadResponse]
    total: int
    page: int
    page_size: int


class LeadStats(BaseModel):
    total: int
    by_status: Dict[str, int]
    by_source: Dict[str, int]
    avg_score: float
    top_sources: List[Dict[str, Any]]


class HuntSourceInfo(BaseModel):
    name: str
    label: str
    description: str
    enabled: bool


class HuntRunResult(BaseModel):
    source: str
    found: int = 0
    added: int = 0
    duplicates: int = 0
    status: str = "completed"
    error: Optional[str] = None


class HuntSummary(BaseModel):
    results: List[HuntRunResult]
    total_found: int
    total_added: int
    total_duplicates: int


class HuntRunResponse(BaseModel):
    id: str
    source: str
    status: str
    found: int = 0
    added: int = 0
    duplicates: int = 0
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class EnrichResult(BaseModel):
    changed: bool
    email: Optional[str] = None
    phone: Optional[str] = None
    fetched: bool = False
    reason: Optional[str] = None


class LeadEventResponse(BaseModel):
    id: str
    lead_id: str
    event_type: str
    description: Optional[str] = None
    created_at: Optional[str] = None


class LeadProposalCreate(BaseModel):
    title: Optional[str] = None
    content: str


class LeadProposalResponse(BaseModel):
    id: str
    lead_id: str
    title: Optional[str] = None
    content: str
    status: str
    model: Optional[str] = None
    meta: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = None
    sent_at: Optional[str] = None


class ActionRequest(BaseModel):
    reason: Optional[str] = None
    note: Optional[str] = None


class ImportResult(BaseModel):
    total: int
    added: int
    duplicates: int
    errors: int = 0


class SendProposalRequest(BaseModel):
    channel: Optional[str] = None  # email | whatsapp | link
    to_email: Optional[str] = None


class SavedLeadListCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None


class SavedLeadListResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    lead_count: int = 0
    created_at: Optional[str] = None


class SavedLeadListDetailResponse(SavedLeadListResponse):
    leads: List[LeadResponse] = []


class SavedLeadListAddRequest(BaseModel):
    lead_id: str


class LeadSavedSearchCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    filters: Optional[Dict[str, Any]] = None


class LeadSavedSearchResponse(BaseModel):
    id: str
    name: str
    filters: Dict[str, Any] = {}
    created_at: Optional[str] = None


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class LeadHunterJobCreate(BaseModel):
    name: Optional[str] = None
    project_id: Optional[str] = None
    criteria: Optional[Dict[str, Any]] = None  # {source, limit, industry, region...}


class LeadHunterJobResponse(BaseModel):
    id: str
    name: Optional[str] = None
    project_id: Optional[str] = None
    status: str
    criteria: Optional[Dict[str, Any]] = None
    progress: Optional[str] = None
    results_count: int = 0
    duplicates_count: int = 0
    error: Optional[str] = None
    meta: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class LeadHunterJobListResponse(BaseModel):
    items: List[LeadHunterJobResponse]
    total: int


# --- Fase 4: RankingWeights (spec §15/§16) ---
class RankingWeights(BaseModel):
    relevance: Dict[str, float] = Field(default_factory=dict)
    lead: Dict[str, float] = Field(default_factory=dict)
    opportunity: Dict[str, float] = Field(default_factory=dict)


# --- Fase 5: búsqueda semántica (spec §14) ---
class SemanticSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(20, ge=1, le=100)


class SemanticSearchResult(BaseModel):
    items: List[LeadResponse] = []
    total: int = 0
    query: str
    backend: str
    model: str
    simulated: bool = False


class SemanticStatus(BaseModel):
    enabled: bool
    backend: str
    model: str
    simulated: bool
    indexed: int
