import json
import re

from django.test import SimpleTestCase

from translator.records import REVIEW_COLUMNS, ReviewRecord
from translator.review_page import render_review_page


RECS = [ReviewRecord(req_id="C.1", title="T", source_text='</script><b>x</b>& "q"', code='rule("C.1")')]
HTML = render_review_page(RECS, "acme <spec>")


def _data(html):
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1))


class ReviewPageTests(SimpleTestCase):
    def test_no_external_resources(self):
        for bad in ('src="http', "src='http", 'href="http', "@import", "url(http", "//cdn"):
            assert bad not in HTML

    def test_script_tag_in_text_is_safe(self):
        data = _data(HTML)
        assert data["records"][0]["source_text"] == '</script><b>x</b>& "q"'
        assert HTML.count("</script>") == HTML.count("<script")

    def test_columns_embedded(self):
        assert _data(HTML)["columns"] == REVIEW_COLUMNS

    def test_spec_name_escaped(self):
        assert "acme &lt;spec&gt;" in HTML
        assert _data(HTML)["spec"] == "acme <spec>"

    def test_page_is_complete_document(self):
        assert HTML.startswith("<!DOCTYPE html>")
        assert "function csvParse" in HTML

    def test_fingerprint_embedded(self):
        data = _data(HTML)
        assert len(data["fingerprint"]) == 64
        assert _data(render_review_page(RECS, "acme <spec>"))["fingerprint"] == data["fingerprint"]
        other = [RECS[0].model_copy(update={"code": "x"})]
        assert _data(render_review_page(other, "acme <spec>"))["fingerprint"] != data["fingerprint"]
