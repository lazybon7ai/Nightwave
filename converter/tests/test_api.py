import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from converter.models import Job


class ConverterApiTests(TestCase):
    def setUp(self):
        self.temp_root = Path(tempfile.mkdtemp(prefix="nightwave-tests-"))
        self.media_root = self.temp_root / "media"
        self.work_root = self.temp_root / "work"
        self.media_root.mkdir()
        self.work_root.mkdir()
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_root,
            CONVERSION_TMP_ROOT=self.work_root,
            NIGHTWAVE_SYNC_CONVERSION=True,
            RATE_LIMIT_MAX_JOBS=100,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(shutil.rmtree, self.temp_root, True)
        cache.clear()

    def post_job(self, **overrides):
        payload = {
            "demo": True,
            "url": "",
            "format": "mp3",
            "quality": "192",
            "rights_confirmed": True,
        }
        payload.update(overrides)
        return self.client.post(
            "/api/jobs/",
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_home_page_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Keep the sound")
        self.assertContains(response, "Convert to audio")

    def test_health_endpoint(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_demo_conversion_end_to_end(self):
        response = self.post_job()
        self.assertEqual(response.status_code, 202)
        job_id = response.json()["id"]

        job = Job.objects.get(pk=job_id)
        self.assertEqual(job.status, Job.Status.READY)
        self.assertEqual(job.stage, Job.Stage.READY)
        self.assertEqual(job.error, "")
        self.assertTrue(job.output_path.exists())
        self.assertGreater(job.file_size, 10_000)
        self.assertAlmostEqual(job.duration_seconds, 12.0, delta=0.5)

        status_response = self.client.get(f"/api/jobs/{job_id}/")
        self.assertEqual(status_response.status_code, 200)
        payload = status_response.json()
        self.assertEqual(payload["status"], "ready")
        self.assertIn("/download/", payload["download_url"])
        self.assertNotIn("source_url", payload)

        download = self.client.get(payload["download_url"])
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])
        body = b"".join(download.streaming_content)
        self.assertGreater(len(body), 10_000)

        job.refresh_from_db()
        self.assertEqual(job.download_count, 1)

    def test_rights_confirmation_is_required(self):
        response = self.post_job(rights_confirmed=False)
        self.assertEqual(response.status_code, 400)
        self.assertIn("right", response.json()["error"].lower())
        self.assertEqual(Job.objects.count(), 0)

    def test_unsupported_source_is_rejected(self):
        response = self.post_job(demo=False, url="https://example.com/watch?v=abc")
        self.assertEqual(response.status_code, 400)
        self.assertIn("supported", response.json()["error"].lower())
        self.assertEqual(Job.objects.count(), 0)

    def test_quality_must_match_format(self):
        response = self.post_job(format="wav", quality="320")
        self.assertEqual(response.status_code, 400)
        self.assertIn("quality", response.json()["error"].lower())
        self.assertEqual(Job.objects.count(), 0)

    def test_invalid_json_is_rejected(self):
        response = self.client.post(
            "/api/jobs/",
            data="{not json",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_rate_limit_returns_429(self):
        with self.settings(RATE_LIMIT_MAX_JOBS=2):
            cache.clear()
            first = self.post_job(demo=False, url="https://example.com/watch")
            second = self.post_job(demo=False, url="https://example.com/watch")
            third = self.post_job(demo=False, url="https://example.com/watch")
        self.assertEqual(first.status_code, 400)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(third.status_code, 429)
        self.assertIn("Retry-After", third)

    def test_expired_download_returns_410(self):
        job = Job.objects.create(
            source_url="demo://nightwave",
            source_host="demo",
            source_kind="demo",
            audio_format="mp3",
            quality="192",
            status=Job.Status.READY,
            stage=Job.Stage.READY,
            file_name="expired.mp3",
            file_size=10,
            rights_confirmed=True,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        exports = self.media_root / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        (exports / "expired.mp3").write_bytes(b"not really audio")

        response = self.client.get(f"/download/{job.pk}/")
        self.assertEqual(response.status_code, 410)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.EXPIRED)

    def test_unready_download_returns_409(self):
        job = Job.objects.create(
            source_url="demo://nightwave",
            source_host="demo",
            source_kind="demo",
            audio_format="mp3",
            quality="192",
            rights_confirmed=True,
        )
        response = self.client.get(f"/download/{job.pk}/")
        self.assertEqual(response.status_code, 409)

    def test_missing_job_returns_404(self):
        response = self.client.get("/api/jobs/00000000-0000-0000-0000-000000000000/")
        self.assertEqual(response.status_code, 404)
