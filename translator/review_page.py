"""Render the self-contained HTML review page."""
from __future__ import annotations

import hashlib
import html
import re
import json

from translator.records import AREAS, REVIEW_COLUMNS, STATUSES, TYPES, ReviewRecord

from translator.paths import REVIEW_PAGE_TEMPLATES as TEMPLATES


def render_review_page(records: list[ReviewRecord], spec_name: str) -> str:
    template = (TEMPLATES / "review_page.html").read_text(encoding="utf-8")
    script = (TEMPLATES / "review_page.js").read_text(encoding="utf-8")
    if "</script" in script.lower():
        raise ValueError("review_page.js must not contain '</script'")
    areas = AREAS + sorted({r.area for r in records} - set(AREAS))
    record_dicts = [r.model_dump() for r in records]
    fingerprint = hashlib.sha256(json.dumps(record_dicts, sort_keys=True).encode("utf-8")).hexdigest()
    data = {
        "spec": spec_name,
        "fingerprint": fingerprint,
        "columns": REVIEW_COLUMNS,
        "areas": areas,
        "types": TYPES,
        "statuses": STATUSES,
        "records": record_dicts,
    }
    # "<" escaped so no text can close the <script> element.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    values = {"__SPEC_NAME__": html.escape(spec_name), "__DATA__": payload, "__SCRIPT__": script}
    return re.sub("__SPEC_NAME__|__DATA__|__SCRIPT__", lambda m: values[m.group(0)], template)
