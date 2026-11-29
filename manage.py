#!/usr/bin/env python
"""`uv run manage.py runserver 4851` serves the API (and web/dist); `make dev` runs it with Vite.
`uv run manage.py spectacular --file schema.yml --validate` writes the OpenAPI schema."""

import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
