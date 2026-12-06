from django.db import models

from reqtool.models import APPLICABILITY, STATUSES  # noqa: E402

STATUS_CHOICES = [(s, s) for s in STATUSES]
DOCUMENT_TYPES = ["Specification", "Technical data package"]
DOCUMENT_TYPE_CHOICES = [(d, d) for d in DOCUMENT_TYPES]
APPLICABILITY_CHOICES = [(a, a) for a in APPLICABILITY]
EXPECTED_CHOICES = [("pass", "Pass"), ("fail", "Fail")]
ACTUAL_CHOICES = EXPECTED_CHOICES + [("error", "Error")]


class Specification(models.Model):
    name = models.CharField(max_length=200, unique=True)
    profile = models.CharField(max_length=100)
    file_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    document_type = models.CharField(max_length=40, choices=DOCUMENT_TYPE_CHOICES, default="Specification")
    kb_version = models.IntegerField(default=0)      # knowledge base version used to translate
    kb_sha256 = models.CharField(max_length=64, blank=True)

    @property
    def type_label(self) -> str:
        """Plural label of this document's group on the landing page."""
        return "Technical data packages" if self.document_type == "Technical data package" else "Specifications"

    @property
    def type_anchor(self) -> str:
        return "tdp" if self.document_type == "Technical data package" else "spec"

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.name


class SourceRow(models.Model):
    spec = models.ForeignKey(Specification, on_delete=models.CASCADE, related_name="rows")
    number = models.IntegerField()
    text = models.TextField()
    assigned = models.BooleanField(default=False)

    class Meta:
        ordering = ["number"]


class Requirement(models.Model):
    spec = models.ForeignKey(Specification, on_delete=models.CASCADE, related_name="requirements")
    order = models.IntegerField()
    req_id = models.CharField(max_length=100)
    title = models.CharField(max_length=500)
    source_rows = models.TextField(blank=True)
    source_text = models.TextField(blank=True)
    area = models.CharField(max_length=100, default="Other")
    type = models.CharField(max_length=50, blank=True)
    translated_by = models.CharField(max_length=200, blank=True)
    categories = models.CharField(max_length=200, default="all")
    code = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Draft")
    reviewed_by = models.CharField(max_length=200, blank=True)
    reviewed_date = models.DateField(null=True, blank=True)
    approved_by = models.CharField(max_length=200, blank=True)
    approved_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    strength = models.CharField(max_length=20, blank=True)
    applicability = models.CharField(max_length=20, choices=APPLICABILITY_CHOICES, default="Applicable")
    na_justification = models.TextField(blank=True)
    key_characteristic = models.BooleanField(default=False)
    kc_suggestion = models.CharField(max_length=300, blank=True)
    kc_note = models.TextField(blank=True)
    kc_owner = models.CharField(max_length=200, blank=True)
    deliverable = models.CharField(max_length=100, blank=True)
    flags = models.TextField(blank=True)   # one flag per line

    @property
    def flag_list(self) -> list[str]:
        return [f for f in self.flags.splitlines() if f.strip()]

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["spec", "req_id"], name="unique_req_per_spec")]

    def __str__(self):
        return f"{self.req_id} {self.title}"

    def tests_current(self):
        return self.tests.filter(code_snapshot=self.code)

    def test_evidence(self) -> tuple[bool, bool]:
        current = self.tests_current()
        return (current.filter(expected="pass", actual="pass").exists(),
                current.filter(expected="fail", actual="fail").exists())


class TestCase(models.Model):
    __test__ = False  # not a unittest class
    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE, related_name="tests")
    inputs = models.JSONField(default=dict)
    expected = models.CharField(max_length=10, choices=EXPECTED_CHOICES)
    actual = models.CharField(max_length=10, choices=ACTUAL_CHOICES)
    detail = models.TextField(blank=True)
    code_snapshot = models.TextField()
    tested_by = models.CharField(max_length=200)
    run_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-run_at", "-id"]

    @property
    def is_current(self) -> bool:
        return self.code_snapshot == self.requirement.code

    @property
    def matches(self) -> bool:
        return self.expected == self.actual
