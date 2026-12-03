import os
import re
from dataclasses import dataclass
from typing import Literal

Policy = Literal["allow", "block", "mask"]
InformationType = Literal["EMAIL", "PHONE", "CONFIDENTIAL"]

EMAIL = re.compile(r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\d)01[016789][ -]?[0-9]{3,4}[ -]?[0-9]{4}(?!\d)")
CONFIDENTIAL_KEYWORDS = ("사내기밀", "사내 기밀", "대외비")


@dataclass(frozen=True)
class SecurityResult:
    policy: Policy
    action: Literal["allow", "block", "mask"]
    detected_types: list[InformationType]


def inspect_prompt(prompt: str) -> tuple[str | None, SecurityResult]:
    configured_policy = os.getenv("DLP_POLICY", "block").strip().lower()
    policy: Policy = "block"
    if configured_policy in ("allow", "mask"):
        policy = configured_policy

    detected: list[InformationType] = []
    if EMAIL.search(prompt):
        detected.append("EMAIL")
    if PHONE.search(prompt):
        detected.append("PHONE")
    if any(keyword in prompt for keyword in CONFIDENTIAL_KEYWORDS):
        detected.append("CONFIDENTIAL")

    if not detected or policy == "allow":
        return prompt, SecurityResult(policy, "allow", detected)
    if policy == "block" or "CONFIDENTIAL" in detected:
        return None, SecurityResult(policy, "block", detected)
    masked = PHONE.sub("[PHONE]", EMAIL.sub("[EMAIL]", prompt))
    return masked, SecurityResult(policy, "mask", detected)
