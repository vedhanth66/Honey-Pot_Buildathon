from .scam_category import ScamCategory
from dataclasses import dataclass, field

@dataclass
class DetectionResult:
    is_scam: bool
    confidence: float
    category: ScamCategory
    indicators: list[str]
    urgency_score: float
    threat_level: str
    impersonation_target: str|None = None
    lifecycle_stage: str|None = None
    advanced_scores: dict[str, float] = field(default_factory=dict)