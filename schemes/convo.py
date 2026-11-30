from dataclasses import dataclass, field
from .persona import Persona
from .scam_category import ScamCategory
from datetime import datetime

@dataclass
class ConversationState:
    session_id: str
    persona: Persona
    scam_category: ScamCategory
    detected_language: str = 'en'
    language_name: str = 'English'
    turn_count: int = 0
    escalation_stage: int = 1
    trust_level: float = 0.3
    extracted_intel: dict = field(default_factory=dict)
    scammer_emotion: str = "confident"
    conversation_notes: list[str] = field(default_factory=list)
    last_response: str = ""
    callback_sent: bool = False
    emotional_drift: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    financial_loss_attempt: bool = False
    detection_confidence: float = 0.0
    threat_level: str = "low"
    lifecycle_stage: str = "unknown"
    conversation_start_time: datetime = field(default_factory=datetime.now)
    scam_flagged: bool = False
    max_confidence: float = 0.0
    
    def __post_init__(self):
        if not self.extracted_intel:
            self.extracted_intel = {
                'bankAccounts': [],
                'ifscCodes': [],
                'tollFreeNumbers': [],
                'upiIds': [],
                'phishingLinks': [],
                'phoneNumbers': [],
                'emailAddresses': [],
                'suspiciousKeywords': [],
                'amounts': [],
                'urlRiskAnalysis': [],
                'domainRiskScore': 0
            }