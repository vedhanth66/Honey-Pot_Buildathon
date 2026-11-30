from enum import Enum

class ScamCategory(Enum):
    BANKING = "banking_fraud"
    UPI = "upi_fraud"
    KYC = "kyc_scam"
    LOTTERY = "lottery_scam"
    TECH_SUPPORT = "tech_support_scam"
    PHISHING = "phishing"
    REFUND = "refund_scam"
    MISSED_CALL = "missed_call_scam"
    DIGITAL_ARREST = "digital_arrest"
    JOB_TASK = "job_task_scam"
    COURIER = "courier_customs"
    UTILITY = "utility_disconnection"
    UNKNOWN = "unknown"