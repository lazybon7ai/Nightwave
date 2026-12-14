from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone


class Job(models.Model):
    """One conversion request and the resulting temporary audio file."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        EXPIRED = "expired", "Expired"

    class Stage(models.TextChoices):
        QUEUED = "queued", "Waiting"
        FETCHING = "fetching", "Getting the source"
        CONVERTING = "converting", "Converting the audio"
        FINISHING = "finishing", "Preparing your download"
        READY = "ready", "Ready"
        FAILED = "failed", "Stopped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_url = models.URLField(max_length=2000)
    source_host = models.CharField(max_length=255, blank=True)
    source_kind = models.CharField(max_length=20, default="platform")

    audio_format = models.CharField(max_length=8)
    quality = models.CharField(max_length=16)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED
    )
    stage = models.CharField(
        max_length=20, choices=Stage.choices, default=Stage.QUEUED
    )
    error = models.TextField(blank=True)

    file_name = models.CharField(max_length=255, blank=True)
    file_size = models.BigIntegerField(null=True, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)

    rights_confirmed = models.BooleanField(default=False)
    download_count = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.id} · {self.audio_format} · {self.status}"

    @property
    def output_path(self) -> Path:
        return settings.MEDIA_ROOT / "exports" / self.file_name

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_at and self.expires_at <= timezone.now())

    @property
    def download_name(self) -> str:
        """A friendly filename that does not reveal the temporary job id."""
        if not self.file_name:
            return f"nightwave.{self.audio_format}"
        return f"nightwave-{self.audio_format}-{str(self.id)[:8]}.{self.audio_format}"

    def mark_ready(self, file_name: str, file_size: int, duration: float) -> None:
        self.file_name = file_name
        self.file_size = file_size
        self.duration_seconds = duration
        self.status = self.Status.READY
        self.stage = self.Stage.READY
        self.expires_at = timezone.now() + timedelta(
            minutes=settings.OUTPUT_EXPIRY_MINUTES
        )
        self.save(
            update_fields=[
                "file_name",
                "file_size",
                "duration_seconds",
                "status",
                "stage",
                "expires_at",
                "updated_at",
            ]
        )

    @classmethod
    def cleanup_expired(cls) -> int:
        """Delete expired audio files and old failed/expired rows.

        This runs opportunistically when a new job is created. A real
        production app would also run it from a scheduled worker.
        """
        now = timezone.now()
        removed = 0
        for job in cls.objects.filter(expires_at__lt=now):
            try:
                job.output_path.unlink(missing_ok=True)
            except OSError:
                pass
            job.delete()
            removed += 1

        stale_before = now - timedelta(days=1)
        for job in cls.objects.filter(
            status__in=[cls.Status.FAILED, cls.Status.EXPIRED],
            created_at__lt=stale_before,
        ):
            try:
                job.output_path.unlink(missing_ok=True)
            except OSError:
                pass
            job.delete()
            removed += 1
        return removed
