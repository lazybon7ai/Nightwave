from __future__ import annotations

import json
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import Job
from .security import DEMO_URL, ValidationError, validate_format_choice, validate_source_url
from .services import process_job


def _client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _check_rate_limit(ip: str) -> int | None:
    """Return seconds to wait when the IP has used its recent allowance."""
    key = f"nightwave-rate:{ip}"
    now = time.time()
    window = settings.RATE_LIMIT_WINDOW_SECONDS
    hits = cache.get(key, [])
    hits = [stamp for stamp in hits if now - stamp < window]
    if len(hits) >= settings.RATE_LIMIT_MAX_JOBS:
        oldest = min(hits)
        return max(1, int(window - (now - oldest)))
    hits.append(now)
    cache.set(key, hits, timeout=window)
    return None


def _json_body(request) -> dict:
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError("The request wasn't valid JSON.") from exc
    if not isinstance(body, dict):
        raise ValidationError("The request wasn't valid JSON.")
    return body


def index(request):
    return render(
        request,
        "index.html",
        {
            "format_options": settings.FORMAT_OPTIONS,
            "max_duration_minutes": settings.MAX_SOURCE_DURATION_SECONDS // 60,
            "max_download_mb": settings.MAX_DOWNLOAD_BYTES // (1024 * 1024),
            "expiry_minutes": settings.OUTPUT_EXPIRY_MINUTES,
        },
    )


@require_POST
def create_job(request):
    try:
        body = _json_body(request)
    except ValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    wait = _check_rate_limit(_client_ip(request))
    if wait is not None:
        response = JsonResponse(
            {
                "error": (
                    f"You've reached the demo limit of {settings.RATE_LIMIT_MAX_JOBS} "
                    f"conversions. Try again in {max(1, wait // 60)} minute(s)."
                )
            },
            status=429,
        )
        response["Retry-After"] = str(wait)
        return response

    try:
        if not body.get("rights_confirmed"):
            raise ValidationError(
                "Please confirm you have the right to convert this media."
            )

        is_demo = body.get("demo") is True
        if is_demo:
            source = validate_source_url(DEMO_URL)
        else:
            source = validate_source_url(body.get("url", ""))

        audio_format, quality = validate_format_choice(
            str(body.get("format", "")),
            str(body.get("quality", "")),
        )
    except ValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    Job.cleanup_expired()
    job = Job.objects.create(
        source_url=source.url,
        source_host=source.host,
        source_kind=source.kind,
        audio_format=audio_format,
        quality=quality,
        rights_confirmed=True,
        expires_at=timezone.now() + timedelta(minutes=settings.OUTPUT_EXPIRY_MINUTES),
    )

    if settings.NIGHTWAVE_SYNC_CONVERSION:
        process_job(str(job.pk))
    else:
        worker = threading.Thread(
            target=process_job,
            args=(str(job.pk),),
            name=f"nightwave-{str(job.pk)[:8]}",
            daemon=True,
        )
        worker.start()

    return JsonResponse(
        {
            "id": str(job.pk),
            "status": job.status,
            "stage": job.stage,
            "status_url": f"/api/jobs/{job.pk}/",
        },
        status=202,
    )


def _job_payload(job: Job) -> dict:
    payload = {
        "id": str(job.id),
        "status": job.status,
        "stage": job.stage,
        "format": job.audio_format,
        "quality": job.quality,
        "error": job.error,
        "download_url": None,
        "download_name": job.download_name if job.status == Job.Status.READY else None,
        "file_size": job.file_size,
        "duration_seconds": job.duration_seconds,
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
    }
    if job.status == Job.Status.READY and not job.is_expired:
        payload["download_url"] = f"/download/{job.id}/"
    return payload


@require_GET
def job_status(request, job_id):
    try:
        job = Job.objects.get(pk=job_id)
    except (Job.DoesNotExist, ValueError):
        raise Http404("Conversion not found")
    return JsonResponse(_job_payload(job))


@require_GET
def download(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    if job.status != Job.Status.READY:
        return JsonResponse({"error": "This file isn't ready yet."}, status=409)
    if job.is_expired:
        Job.objects.filter(pk=job.pk).update(status=Job.Status.EXPIRED)
        return JsonResponse(
            {"error": "That download link has expired. Convert the source again."},
            status=410,
        )

    path = job.output_path
    if not path.exists():
        Job.objects.filter(pk=job.pk).update(status=Job.Status.EXPIRED)
        return JsonResponse(
            {"error": "That file is no longer available. Convert the source again."},
            status=410,
        )

    Job.objects.filter(pk=job.pk).update(download_count=job.download_count + 1)
    response = FileResponse(
        open(path, "rb"),
        as_attachment=True,
        filename=job.download_name,
        content_type="application/octet-stream",
    )
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def health(request):
    return JsonResponse({"status": "ok", "service": "nightwave"})
