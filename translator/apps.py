from django.apps import AppConfig


class TranslatorConfig(AppConfig):
    """Requirement translation engine: segmenting, translating, checking reviews.

    It has no database models; the reviews app stores what it produces.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "translator"
