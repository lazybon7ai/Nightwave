"""Regenerate the built-in demo clip with FFmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create assets/demo/nightwave-demo.mp4 (a short synthetic test clip)."

    def handle(self, *args, **options):
        if not shutil.which("ffmpeg"):
            raise CommandError("FFmpeg is not installed or not on PATH.")

        destination = Path(settings.DEMO_CLIP_PATH)
        destination.parent.mkdir(parents=True, exist_ok=True)

        font = None
        for candidate in (
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ):
            if Path(candidate).exists():
                font = candidate
                break

        filters = [
            "[1:a]showwaves=s=640x140:mode=cline:colors=0xF2B35C|0x76E0D2:rate=25,format=rgba[wave]",
            "[0:v][wave]overlay=0:150:format=auto",
            "drawbox=x=40:y=144:w=560:h=1:color=0x2a3a45@0.8:t=fill",
            "format=yuv420p[v]",
        ]
        if font:
            filters.insert(
                2,
                "drawtext=fontfile={font}:text='NIGHTWAVE':fontcolor=0xF2EEE6:fontsize=40:x=40:y=44".format(
                    font=font
                ),
            )
            filters.insert(
                3,
                "drawtext=fontfile={font}:text='DEMO SIGNAL / 12 SECONDS':fontcolor=0x9FB0BB:fontsize=15:x=42:y=100".format(
                    font=font
                ),
            )
            filters.insert(
                4,
                "drawtext=fontfile={font}:text='SYNTHETIC AUDIO':fontcolor=0xF2B35C:fontsize=13:x=42:y=124".format(
                    font=font
                ),
            )

        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "gradients=s=640x360:c0=0x070b10:c1=0x16242e:x0=0:y0=0:x1=640:y1=360:d=12:speed=0.015",
            "-f",
            "lavfi",
            "-i",
            "aevalsrc=0.07*(1+0.55*sin(2*PI*0.5*t))*(sin(2*PI*220*t)+0.7*sin(2*PI*277.18*t)+0.5*sin(2*PI*329.63*t)):s=44100:d=12",
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-map",
            "1:a",
            "-t",
            "12",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "24",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(destination),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise CommandError(f"FFmpeg failed: {result.stderr[-1000:]}")
        self.stdout.write(self.style.SUCCESS(f"Created {destination}"))
