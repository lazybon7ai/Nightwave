"""The actual media pipeline: fetch, inspect, convert, and publish.

Keeping this in one module makes the Django view easy to read. A request only
creates a Job row; this code does the slow work in a background thread.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections

from .models import Job

logger = logging.getLogger(__name__)


class ConversionError(Exception):
    """A pipeline failure with a message that is safe to show to a visitor."""


class _YtDlpLogger:
    """Send yt-dlp's noisy output to our log instead of the visitor."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        logger.info("yt-dlp warning: %s", message)

    def error(self, message: str) -> None:
        logger.warning("yt-dlp error: %s", message)


def _set_stage(job: Job, stage: str) -> None:
    Job.objects.filter(pk=job.pk).update(stage=stage)
    job.stage = stage


def _fail(job: Job, message: str) -> None:
    logger.info("Job %s failed: %s", job.pk, message)
    Job.objects.filter(pk=job.pk).update(
        status=Job.Status.FAILED,
        stage=Job.Stage.FAILED,
        error=message,
    )
    try:
        job.output_path.unlink(missing_ok=True)
    except OSError:
        pass


def _fetch_with_ytdlp(url: str, workdir: Path) -> Path:
    try:
        import yt_dlp
        from yt_dlp.utils import match_filter_func
    except ImportError as exc:
        raise ConversionError(
            "The media downloader is not installed. Run `uv sync` and restart the server."
        ) from exc

    output_template = str(workdir / "source.%(ext)s")
    options = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "restrictfilenames": True,
        "cachedir": False,
        "socket_timeout": 30,
        "retries": 1,
        "fragment_retries": 1,
        "extractor_retries": 1,
        "max_filesize": settings.MAX_DOWNLOAD_BYTES,
        "match_filter": match_filter_func(
            f"duration <= {settings.MAX_SOURCE_DURATION_SECONDS}"
        ),
        "logger": _YtDlpLogger(),
    }

    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        technical = str(exc).lower()
        if "max-filesize" in technical or "larger than" in technical:
            raise ConversionError(
                f"That file is larger than the {settings.MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB limit."
            ) from exc
        if "duration" in technical:
            raise ConversionError(
                f"That video is longer than the {settings.MAX_SOURCE_DURATION_SECONDS // 60}-minute limit."
            ) from exc
        logger.warning("yt-dlp download failed: %s", exc)
        raise ConversionError(
            "We couldn't fetch that link. Check that it is public, still available, "
            "and from a supported source."
        ) from exc
    except Exception as exc:  # yt-dlp can raise several extractor-specific errors
        logger.exception("Unexpected yt-dlp failure")
        raise ConversionError(
            "The source could not be read. Try another public link."
        ) from exc

    media_files = [
        path
        for path in workdir.iterdir()
        if path.is_file()
        and path.suffix.lower()
        in {".mp4", ".m4v", ".webm", ".mov", ".mkv", ".m4a", ".mp3", ".wav", ".flac", ".ogg"}
    ]
    if not media_files:
        raise ConversionError("The source didn't contain a downloadable media file.")

    return max(media_files, key=lambda path: path.stat().st_size)


def _probe_duration(path: Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return float(result.stdout.strip())
    except (ValueError, subprocess.TimeoutExpired):
        return 0.0


def _build_ffmpeg_command(source: Path, destination: Path, audio_format: str, quality: str) -> list[str]:
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-vn",
        "-map_metadata",
        "-1",
    ]

    if audio_format == "mp3":
        command += ["-c:a", "libmp3lame", "-b:a", f"{quality}k"]
    elif audio_format == "m4a":
        command += ["-c:a", "aac", "-b:a", f"{quality}k", "-movflags", "+faststart"]
    elif audio_format == "wav":
        command += ["-c:a", "pcm_s16le"]
    elif audio_format == "flac":
        command += ["-c:a", "flac", "-compression_level", "5"]
    else:  # Validation should make this impossible, but keep the pipeline safe.
        raise ConversionError("That audio format isn't supported by the converter.")

    command.append(str(destination))
    return command


def _convert_audio(source: Path, destination: Path, audio_format: str, quality: str) -> None:
    command = _build_ffmpeg_command(source, destination, audio_format, quality)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=settings.FFMPEG_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ConversionError(
            "FFmpeg is not installed on this machine. Install FFmpeg and try again."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ConversionError(
            "That conversion took too long. Try a shorter clip or a lower bitrate."
        ) from exc

    if result.returncode != 0:
        logger.warning("FFmpeg failed: %s", result.stderr[-2000:])
        raise ConversionError(
            "The audio engine couldn't convert that file. Try another format or source."
        )


def _source_for_job(job: Job, workdir: Path) -> Path:
    if job.source_kind == "demo":
        demo_path = Path(settings.DEMO_CLIP_PATH)
        if not demo_path.exists():
            raise ConversionError(
                "The demo clip is missing. Run `uv run python manage.py make_demo_clip`."
            )
        destination = workdir / "source.mp4"
        shutil.copy2(demo_path, destination)
        return destination
    return _fetch_with_ytdlp(job.source_url, workdir)


def process_job(job_id: str) -> None:
    """Run one conversion. Safe to call from a thread or a test."""
    try:
        job = Job.objects.get(pk=job_id)
    except Job.DoesNotExist:
        return

    if job.status in {Job.Status.READY, Job.Status.EXPIRED}:
        return

    workdir: Path | None = None
    try:
        Job.objects.filter(pk=job.pk).update(
            status=Job.Status.PROCESSING,
            stage=Job.Stage.FETCHING,
            error="",
        )
        job.status = Job.Status.PROCESSING
        workdir = Path(
            tempfile.mkdtemp(prefix="nightwave-", dir=settings.CONVERSION_TMP_ROOT)
        )

        source = _source_for_job(job, workdir)
        duration = _probe_duration(source)
        if duration and duration > settings.MAX_SOURCE_DURATION_SECONDS:
            raise ConversionError(
                f"That video is longer than the {settings.MAX_SOURCE_DURATION_SECONDS // 60}-minute limit."
            )

        _set_stage(job, Job.Stage.CONVERTING)
        extension = settings.FORMAT_OPTIONS[job.audio_format]["extension"]
        converted = workdir / f"converted.{extension}"
        _convert_audio(source, converted, job.audio_format, job.quality)

        if not converted.exists():
            raise ConversionError("The converter finished without producing a file.")

        size = converted.stat().st_size
        if size > settings.MAX_OUTPUT_BYTES:
            raise ConversionError(
                f"The converted file is over the {settings.MAX_OUTPUT_BYTES // (1024 * 1024)} MB limit."
            )

        _set_stage(job, Job.Stage.FINISHING)
        exports = Path(settings.MEDIA_ROOT) / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        file_name = f"{job.pk}.{extension}"
        destination = exports / file_name
        destination.unlink(missing_ok=True)
        shutil.move(str(converted), str(destination))
        job.mark_ready(
            file_name=file_name,
            file_size=size,
            duration=round(duration, 2) if duration else 0,
        )
    except ConversionError as exc:
        _fail(job, str(exc))
    except Exception:
        logger.exception("Unexpected failure for job %s", job.pk)
        _fail(job, "Something went wrong while converting that file. Please try again.")
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
        close_old_connections()
