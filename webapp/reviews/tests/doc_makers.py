"""The repo's test-only document builders (tests/doc_makers.py), loaded by path.

The top-level `tests` package is not importable from here by name, so load the file directly."""
import importlib.util

from django.conf import settings

_spec = importlib.util.spec_from_file_location("repo_doc_makers", settings.REPO_ROOT / "tests" / "doc_makers.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

make_pdf = _module.make_pdf
text_ops = _module.text_ops
grid_ops = _module.grid_ops
make_docx = _module.make_docx
make_pptx = _module.make_pptx
encrypted_pdf = _module.encrypted_pdf
