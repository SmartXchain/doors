from django.db import models

from translator.records import APPLICABILITY, STATUSES  # noqa: E402

STATUS_CHOICES = [(s, s) for s in STATUSES]
DOCUMENT_TYPES = ["Specification", "Technical data package"]
DOCUMENT_TYPE_CHOICES = [(d, d) for d in DOCUMENT_TYPES]
APPLICABILITY_CHOICES = [(a, a) for a in APPLICABILITY]
EXPECTED_CHOICES = [("pass", "Pass"), ("fail", "Fail")]
ACTUAL_CHOICES = EXPECTED_CHOICES + [("error", "Error")]
ROLES = ["Engineer", "Quality", "Both"]


class Person(models.Model):
    """Someone who may sign (managed in Django admin)."""
    name = models.CharField(max_length=200, unique=True)
    role = models.CharField(max_length=20, choices=[(r, r) for r in ROLES])
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "people"

    def __str__(self):
        return f"{self.name} ({self.role})"


class Profile(models.Model):
    """A customer document profile; its settings live in insert-only revisions."""
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def latest(self) -> "ProfileRevision":
        return self.revisions.order_by("-created_at", "-pk").first()


class InsertOnly(models.Model):
    """Rows that are written once and never changed or deleted."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError(f"{type(self).__name__} records cannot be changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(f"{type(self).__name__} records cannot be changed")


class ProfileRevision(InsertOnly):
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="revisions")
    rev = models.CharField(max_length=10)            # "-", then A, B, ... Z, AA
    settings_yaml = models.TextField()
    sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.CharField(max_length=200)
    reason = models.TextField()

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["profile", "rev"], name="unique_rev_per_profile")]

    def __str__(self):
        return f"{self.profile.name} Rev {self.label}"

    @property
    def label(self) -> str:
        return "–" if self.rev == "-" else self.rev

    def settings(self):
        """The translator Profile for this revision."""
        from translator.paths import PROFILES_DIR
        from translator.profile import profile_from_yaml
        return profile_from_yaml(self.settings_yaml, PROFILES_DIR)


class DefinitionsVersion(InsertOnly):
    """A recorded copy of translator/data/standards/definitions.yaml (the translation knowledge base)."""
    version = models.IntegerField()
    content = models.TextField()
    sha256 = models.CharField(max_length=64, unique=True)
    loaded_at = models.DateTimeField(auto_now_add=True)
    loaded_by = models.CharField(max_length=200)

    class Meta:
        ordering = ["loaded_at", "pk"]

    def __str__(self):
        return f"Definitions v{self.version}"

    def knowledge(self):
        from translator.knowledge import knowledge_from_bytes
        return knowledge_from_bytes(self.content.encode("utf-8"))


class SpecificationManager(models.Manager):
    """Leaves out the stored original file (up to 50 MB); it loads only when read."""

    def get_queryset(self):
        return super().get_queryset().defer("source_file")


class Specification(models.Model):
    objects = SpecificationManager()
    name = models.CharField(max_length=200, unique=True)
    profile = models.CharField(max_length=100)
    file_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    document_type = models.CharField(max_length=40, choices=DOCUMENT_TYPE_CHOICES, default="Specification")
    kb_version = models.IntegerField(default=0)      # knowledge base version used to translate
    kb_sha256 = models.CharField(max_length=64, blank=True)
    profile_revision = models.ForeignKey(ProfileRevision, on_delete=models.PROTECT, null=True, related_name="uploads")
    definitions = models.ForeignKey(DefinitionsVersion, on_delete=models.PROTECT, null=True, related_name="uploads")
    retranslated_from = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name="retranslations")
    source_kind = models.CharField(max_length=10, default="csv")     # csv, pdf, docx or pptx
    source_file = models.BinaryField(null=True, editable=False)      # the original upload (not for CSV)
    document_report = models.JSONField(default=dict)                 # DocumentReport: tables, blank pages, figures

    @property
    def report(self):
        """The conversion report of a PDF, Word or PowerPoint upload; None for CSV."""
        from translator.documents import DocumentReport
        return DocumentReport(**self.document_report) if self.document_report else None

    @property
    def data_version(self) -> str:
        from django.utils import timezone
        return timezone.localtime(self.uploaded_at).strftime("%Y-%m-%d %H:%M") if self.uploaded_at else ""

    @property
    def translation_version(self) -> str:
        rev = self.profile_revision.label if self.profile_revision else "?"
        defs = self.definitions.version if self.definitions else self.kb_version
        return f"{self.profile} Rev {rev} · data {self.data_version} · definitions v{defs}"

    @property
    def type_label(self) -> str:
        """Plural label of this document's group on the landing page."""
        return "Data packages" if self.document_type == "Technical data package" else "Specifications"

    @property
    def type_url_name(self) -> str:
        """URL name of the list page for this upload's document type."""
        return "tdp_list" if self.document_type == "Technical data package" else "spec_list"

    class Meta:
        ordering = ["-uploaded_at"]
        base_manager_name = "objects"   # requirement.spec and other relations defer the file too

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
    auto_type = models.CharField(max_length=40, blank=True)          # what the translator produced,
    auto_translated_by = models.CharField(max_length=200, blank=True)  # never edited (re-translate compares it)
    auto_code = models.TextField(blank=True)
    carry_note = models.CharField(max_length=200, blank=True)        # why it went to Draft on re-translate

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
