from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from converter.security import (
    DEMO_URL,
    ValidationError,
    validate_format_choice,
    validate_source_url,
)


@override_settings(
    SOURCE_HOSTS=["youtube.com", "youtu.be", "vimeo.com"],
    DIRECT_MEDIA_HOSTS=["archive.org"],
    DIRECT_MEDIA_EXTENSIONS={".mp4", ".mp3"},
)
class SourceValidationTests(SimpleTestCase):
    @patch("converter.security._resolve_ips", return_value={"93.184.216.34"})
    def test_accepts_platform_subdomain(self, _resolve):
        source = validate_source_url("https://m.youtube.com/watch?v=abc123")
        self.assertEqual(source.kind, "platform")
        self.assertEqual(source.host, "m.youtube.com")

    @patch("converter.security._resolve_ips", return_value={"93.184.216.34"})
    def test_accepts_short_platform_link(self, _resolve):
        source = validate_source_url("https://youtu.be/abc123")
        self.assertEqual(source.kind, "platform")

    @patch("converter.security._resolve_ips", return_value={"93.184.216.34"})
    def test_accepts_approved_direct_media(self, _resolve):
        source = validate_source_url("https://archive.org/download/item/clip.mp4")
        self.assertEqual(source.kind, "direct")

    def test_accepts_demo_url_without_network(self):
        source = validate_source_url(DEMO_URL)
        self.assertEqual(source.kind, "demo")

    def test_rejects_unsupported_platform(self):
        with self.assertRaisesMessage(ValidationError, "isn't supported"):
            validate_source_url("https://example.com/watch?v=abc")

    def test_rejects_direct_file_from_unapproved_host(self):
        with self.assertRaisesMessage(ValidationError, "approved media hosts"):
            validate_source_url("https://example.com/clip.mp4")

    def test_rejects_non_http_scheme(self):
        with self.assertRaisesMessage(ValidationError, "http://"):
            validate_source_url("ftp://youtube.com/watch?v=abc")

    def test_rejects_credentials_in_url(self):
        with self.assertRaisesMessage(ValidationError, "username or password"):
            validate_source_url("https://youtube.com@127.0.0.1/watch")

    def test_rejects_non_standard_port(self):
        with self.assertRaisesMessage(ValidationError, "ports 80 and 443"):
            validate_source_url("https://youtube.com:8080/watch")

    def test_rejects_localhost(self):
        with self.assertRaisesMessage(ValidationError, "Local addresses"):
            validate_source_url("http://localhost/clip.mp4")

    def test_rejects_private_ip_literal(self):
        with self.assertRaisesMessage(ValidationError, "Private or local"):
            validate_source_url("http://127.0.0.1/clip.mp4")

    @patch("converter.security._resolve_ips", return_value={"10.0.0.5"})
    def test_rejects_hostname_that_resolves_privately(self, _resolve):
        with self.assertRaisesMessage(ValidationError, "private address"):
            validate_source_url("https://youtube.com/watch?v=abc")

    def test_rejects_lookalike_domain(self):
        with self.assertRaisesMessage(ValidationError, "isn't supported"):
            validate_source_url("https://evil-youtube.com/watch?v=abc")

    def test_rejects_empty_link(self):
        with self.assertRaisesMessage(ValidationError, "Paste a video link"):
            validate_source_url("   ")


class FormatValidationTests(SimpleTestCase):
    def test_accepts_mp3_quality(self):
        self.assertEqual(validate_format_choice("mp3", "320"), ("mp3", "320"))

    def test_accepts_lossless_wav(self):
        self.assertEqual(validate_format_choice("wav", "lossless"), ("wav", "lossless"))

    def test_rejects_unsupported_format(self):
        with self.assertRaisesMessage(ValidationError, "MP3, M4A, WAV, or FLAC"):
            validate_format_choice("ogg", "128")

    def test_rejects_quality_from_another_format(self):
        with self.assertRaisesMessage(ValidationError, "Choose a quality"):
            validate_format_choice("wav", "320")
