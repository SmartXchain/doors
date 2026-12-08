from django.contrib import admin

from reviews.models import DefinitionsVersion, Person, Profile, ProfileRevision

admin.site.site_header = "Requirements Review admin"


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "active")
    list_filter = ("role", "active")
    search_fields = ("name",)


class ReadOnlyAdmin(admin.ModelAdmin):
    """Shown for reference; changed only on the site's own pages (revisions are insert-only)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Profile)
class ProfileAdmin(ReadOnlyAdmin):
    list_display = ("name", "created_at")


@admin.register(ProfileRevision)
class ProfileRevisionAdmin(ReadOnlyAdmin):
    list_display = ("profile", "rev", "created_at", "changed_by", "reason")
    list_filter = ("profile",)


@admin.register(DefinitionsVersion)
class DefinitionsVersionAdmin(ReadOnlyAdmin):
    list_display = ("version", "loaded_at", "loaded_by", "sha256")
