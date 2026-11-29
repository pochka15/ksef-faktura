"""Where the endpoints get their `Workspace`: one per request, so edits to config.json apply on the next click.
Tests replace `factory` to inject a fake transport, a fake token store and a temp folder."""

from collections.abc import Callable

from workspace import Workspace


def _default() -> Workspace:
    from django.conf import settings

    return Workspace(envs=settings.KSEF_ENVS, cache_invoices=True)


factory: Callable[[], Workspace] = _default


def workspace() -> Workspace:
    return factory()
