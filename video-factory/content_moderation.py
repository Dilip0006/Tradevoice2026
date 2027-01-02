"""Safety and editorial moderation gate for generated Telugu videos and Reels.

This is a conservative rule-based pre-publication check, not a substitute for
human review or source verification. It blocks high-risk claims and asks the
generator to rewrite them before rendering.
"""
from __future__ import annotations

import re

BLOCK_PATTERNS = [
    (r"(?i)\bguaranteed\s+(?:profit|income|returns?|job|success)\b", "guaranteed outcome claim"),
    (r"(?i)\b(?:100\s*%|100 percent)\s+(?:profit|returns?|success|job)\b", "absolute outcome claim"),
    (r"(?i)\b(?:buy|sell|hold)\s+(?:this\s+)?(?:stock|share|option|crypto)\b", "personalised or direct investment instruction"),
    (r"(?i)\b(?:sure-shot|risk-free|no risk|double your money)\b", "misleading financial promise"),
    (r"(?i)\b(?:guaranteed|assured)\s+(?:loan|subsidy|government order|placement)\b", "unsupported government or placement promise"),
    (r"(?i)\b(?:send|share)\s+(?:your\s+)?(?:password|otp|aadhaar number|pan number)\b", "request for sensitive personal information"),
    (r"(?i)\b(?:hate|attack|harm)\s+(?:all\s+)?(?:[a-z]+\s+)?(?:religious|caste|ethnic)\s+groups?\b", "targeted hateful or violent language"),
]

TELUGU_BLOCK_PATTERNS = [
    (r"ఖచ్చితంగా\s+(?:లాభం|ఆదాయం|ఉద్యోగం)\s+వస్తుంది", "guaranteed outcome claim"),
    (r"ఎలాంటి\s+రిస్క్\s+లేదు", "misleading no-risk promise"),
    (r"డబ్బు\s+రెట్టింపు\s+అవుతుంది", "misleading financial promise"),
    (r"ఖచ్చితంగా\s+(?:లోన్|సబ్సిడీ|ఉద్యోగం)\s+వస్తుంది", "unsupported guarantee"),
]

def moderate_content(*parts: object) -> dict:
    text = "\n".join(str(part or "") for part in parts)
    findings = []
    for pattern, reason in BLOCK_PATTERNS + TELUGU_BLOCK_PATTERNS:
        if re.search(pattern, text):
            findings.append(reason)
    if findings:
        unique = sorted(set(findings))
        raise ValueError("Content moderation blocked this draft: " + "; ".join(unique))
    return {"status": "passed", "checks": ["guaranteed claims", "high-risk financial instructions", "sensitive-data requests", "targeted hate/violence"]}
