"""Core data models shared by every stage of the tool."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

REVIEW_COLUMNS: list[str] = [
    "req_id", "title", "source_rows", "source_text", "area", "type",
    "translated_by", "categories", "code", "status", "reviewed_by",
    "reviewed_date", "approved_by", "approved_date", "notes",
    # quality fields (appended so older files keep their column positions)
    "document_type", "strength", "applicability", "na_justification",
    "key_characteristic", "kc_note", "kc_owner", "deliverable", "flags", "kb_version",
    # version stamps (appended)
    "profile", "profile_rev", "data_version",
]
LEGACY_REVIEW_COLUMNS: list[str] = REVIEW_COLUMNS[:15]
QUALITY_REVIEW_COLUMNS: list[str] = REVIEW_COLUMNS[:25]

AREAS = ["Parts list", "Material selection", "Prohibited materials",
         "Design requirements", "Other"]
TYPES = ["Data check", "Evidence", "Needs manual translation", "Recommendation", "Informational"]
STATUSES = ["Draft", "Reviewed", "Approved", "Rejected"]
APPLICABILITY = ["Applicable", "Not applicable"]


class Row(BaseModel):
    number: int
    text: str


class Requirement(BaseModel):
    req_id: str
    title: str
    lines: list[Row]
    rationale: list[Row] = []
    area: str = "Other"
    id_row: Optional[int] = None   # row holding the section number, if not already in lines
    sentence: str = ""             # sentence mode: the requirement sentence to translate

    @property
    def rows(self) -> list[int]:
        nums = {r.number for r in self.lines + self.rationale}
        if self.id_row is not None:
            nums.add(self.id_row)
        return sorted(nums)

    @property
    def text(self) -> str:
        return " ".join(r.text for r in self.lines if r.text)


class Translation(BaseModel):
    req_id: str
    type: str
    translated_by: str
    code: str
    strength: str = ""
    flags: list[str] = []
    kc_suggestion: str = ""
    deliverable: str = ""


class ReviewRecord(BaseModel):
    req_id: str
    title: str = ""
    source_rows: str = ""
    source_text: str = ""
    area: str = "Other"
    type: str = ""
    translated_by: str = ""
    categories: str = "all"
    code: str = ""
    status: str = "Draft"
    reviewed_by: str = ""
    reviewed_date: str = ""
    approved_by: str = ""
    approved_date: str = ""
    notes: str = ""
    document_type: str = "Specification"
    strength: str = ""
    applicability: str = "Applicable"
    na_justification: str = ""
    key_characteristic: str = "no"
    kc_note: str = ""
    kc_owner: str = ""
    deliverable: str = ""
    flags: str = ""          # one flag per "; "
    kb_version: str = ""
    profile: str = ""
    profile_rev: str = ""
    data_version: str = ""


def format_rows(rows: list[int]) -> str:
    """Compact row numbers: [7102, 7103, 7104, 7110] -> "7102-7104;7110"."""
    nums = sorted(set(rows))
    parts: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        parts.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ";".join(parts)
