"""A local, single-user API: no database, no auth, JSON only. Only localhost may call it (see `security`)."""

import os
from pathlib import Path

from faktura.env import Env

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "web" / "dist"

SECRET_KEY = "local-only"  # nothing is signed: no sessions, no auth
DEBUG = os.environ.get("KSEF_DEBUG") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ROOT_URLCONF = "server.urls"
INSTALLED_APPS = ["rest_framework", "drf_spectacular"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware", "server.security.same_origin"]
DATABASES: dict = {}
USE_TZ = True
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]

# The KSeF environments this process offers: production only, unless started as `ksef --test-envs`
# (test and demo matter only while trying things out). The endpoints refuse any other.
KSEF_ENVS = list(Env) if os.environ.get("KSEF_TEST_ENVS") == "1" else [Env.PROD]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "ksef",
    "VERSION": "0.2.0",
    "POSTPROCESSING_HOOKS": [],  # keep enums inline, as pydantic writes them
    "OAS_VERSION": "3.1.0",  # pydantic writes JSON Schema 2020-12 (`type: null`)
}
