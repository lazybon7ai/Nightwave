from django.contrib import admin

from .models import Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "audio_format",
        "quality",
        "status",
        "stage",
        "created_at",
        "expires_at",
        "download_count",
    )
    list_filter = ("status", "stage", "audio_format")
    search_fields = ("id", "source_host")
    readonly_fields = (
        "id",
        "source_url",
        "source_host",
        "source_kind",
        "audio_format",
        "quality",
        "status",
        "stage",
        "error",
        "file_name",
        "file_size",
        "duration_seconds",
        "rights_confirmed",
        "download_count",
        "created_at",
        "updated_at",
        "expires_at",
    )
