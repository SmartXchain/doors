from django import forms

from reviews.services import available_profiles


class UploadForm(forms.Form):
    name = forms.CharField(max_length=200, label="Specification name",
                           widget=forms.TextInput(attrs={"class": "form-control"}))
    file = forms.FileField(label="CSV file (row number, text)",
                           error_messages={"required": "Choose a CSV file to upload"},
                           widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv"}))
    profile = forms.ChoiceField(label="Profile", widget=forms.Select(attrs={"class": "form-select"}))
    document_type = forms.ChoiceField(
        label="Document type", choices=[("", "Choose…"), ("Specification", "Specification (customer)"),
                                        ("Technical data package", "Technical data package")],
        error_messages={"required": "Choose the document type"},
        widget=forms.Select(attrs={"class": "form-select"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["profile"].choices = [(p, p) for p in available_profiles()]


class NotesForm(forms.Form):
    notes = forms.CharField(required=False, label="Engineer notes",
                            widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))


from reqtool.models import AREAS, STATUSES  # noqa: E402


class CodeForm(forms.Form):
    code = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "form-control code-box", "rows": 10,
                                                        "spellcheck": "false"}))


class SignoffForm(forms.Form):
    status = forms.ChoiceField(choices=[(s, s) for s in STATUSES if s != "Not applicable"], widget=forms.Select(attrs={"class": "form-select"}))
    reviewed_by = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs={"class": "form-control"}))
    reviewed_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}))
    approved_by = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs={"class": "form-control"}))
    approved_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}))
    area = forms.ChoiceField(choices=[(a, a) for a in AREAS], widget=forms.Select(attrs={"class": "form-select"}))
    categories = forms.CharField(required=False, max_length=200, label="Applies to equipment categories",
                                 widget=forms.TextInput(attrs={"class": "form-control"}))
    notes = forms.CharField(required=False, label="Reviewer notes",
                            widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))
