#!/usr/bin/env python
"""Django's command-line entry point for Nightwave."""

import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nightwave.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django is not installed. Run `uv sync` from the project folder first."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
