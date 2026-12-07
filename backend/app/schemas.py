from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

Decision = Literal["APPROVE", "REJECT", "ESCALATE", "REQUEST_EVIDENCE"]

class DocumentRecord(BaseModel):
    source_id: str
    source_type: Literal["invoice", "purchase_order", "goods_receipt", "vendor_record"]
    vendor: Optional[str] = None
    document_number: Optional[str] = None
    amount: Optional[float] = None
    currency: str = "INR"
    quantity: Optional[float] = None
    invoice_id: Optional[str] = None
    purchase_order: Optional[str] = None
    received_quantity: Optional[float] = None
    date: Optional[str] = None
    raw_text: Optional[str] = None
    source_locator: Optional[str] = None
    # Provenance / extraction quality (absent for structured JSON input)
    field_confidence: Optional[dict[str, float]] = None
    field_snippets: Optional[dict[str, str]] = None
    file_sha256: Optional[str] = None
    extraction_method: Optional[str] = None

class AnalyzeRequest(BaseModel):
    case_name: str = "Untitled case"
    invoice: DocumentRecord
    purchase_order: Optional[DocumentRecord] = None
    goods_receipt: Optional[DocumentRecord] = None
    vendor_record: Optional[DocumentRecord] = None
    tolerance_percent: float = Field(default=0.0, ge=0, le=100)
    check_duplicates: bool = True
    require_vendor_master: bool = True

class EvidenceItem(BaseModel):
    evidence_id: str
    source_id: str
    source_type: str
    field: str
    value: Any
    source_locator: Optional[str] = None
    status: Literal["VERIFIED", "CONFLICTED", "MISSING", "INFORMATIONAL"] = "INFORMATIONAL"
    extraction_confidence: Optional[float] = None
    snippet: Optional[str] = None
    file_sha256: Optional[str] = None

class PolicyCheck(BaseModel):
    rule_id: str
    description: str
    result: Literal["PASSED", "FAILED", "NOT_CHECKED"]
    details: str
    evidence_ids: list[str] = []
    policy_ref: Optional[str] = None

class AnalyzeResponse(BaseModel):
    decision_id: str
    case_name: str
    decision: Decision
    rationale: str
    evidence_sufficiency: float
    evidence: list[EvidenceItem]
    conflicts: list[dict[str, Any]]
    missing_evidence: list[str]
    policy_checks: list[PolicyCheck]
    audit_hash: str
    created_at: str

class FieldCorrection(BaseModel):
    source_type: Literal["invoice", "purchase_order", "goods_receipt", "vendor_record"]
    field: str
    true_value: Any

class FeedbackRequest(BaseModel):
    actual_outcome: Literal["CORRECT", "INCORRECT", "PENDING"]
    actual_decision: Optional[Decision] = None   # what the decision should have been
    outcome_event: str = ""                       # e.g. "duplicate payment found"
    corrected_fields: list[FieldCorrection] = []  # enables counterfactual replay
    notes: str = ""
