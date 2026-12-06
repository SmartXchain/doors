"""Render the self-contained HTML review page."""
from __future__ import annotations

import html
import re
import json
from pathlib import Path

from reqtool.models import AREAS, REVIEW_COLUMNS, STATUSES, TYPES, ReviewRecord

TEMPLATES = Path(__file__).parent / "templates"


def render_review_page(records: list[ReviewRecord], spec_name: str) -> str:
    template = (TEMPLATES / "review.html").read_text(encoding="utf-8")
    script = (TEMPLATES / "review.js").read_text(encoding="utf-8")
    if "</script" in script.lower():
        raise ValueError("review.js must not contain '</script'")
    areas = AREAS + sorted({r.area for r in records} - set(AREAS))
    data = {
        "spec": spec_name,
        "columns": REVIEW_COLUMNS,
        "areas": areas,
        "types": TYPES,
        "statuses": STATUSES,
        "records": [r.model_dump() for r in records],
    }
    # "<" escaped so no text can close the <script> element.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    values = {"__SPEC_NAME__": html.escape(spec_name), "__DATA__": payload, "__SCRIPT__": script}
    return re.sub("__SPEC_NAME__|__DATA__|__SCRIPT__", lambda m: values[m.group(0)], template)
