import os

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden


def dev_origins() -> set[str]:
    """`KSEF_WEB_ORIGIN` (set by `make dev`): the Vite page, whose `/api` proxy keeps the browser's `Origin`."""
    origin = os.environ.get("KSEF_WEB_ORIGIN", "").rstrip("/")
    if not origin:
        return set()
    port = origin.rsplit(":", 1)[-1]
    return {origin, f"http://localhost:{port}", f"http://127.0.0.1:{port}"}


def same_origin(get_response):
    """A browser `Origin`, if sent, must be this server's own page (or the dev page): any other local page, even
    on another localhost port, is refused. With `ALLOWED_HOSTS` this is the CSRF and DNS-rebinding defence,
    since there is no auth."""

    def middleware(request: HttpRequest) -> HttpResponse:
        origin = request.META.get("HTTP_ORIGIN")
        if origin and origin != f"{request.scheme}://{request.get_host()}" and origin not in dev_origins():
            return HttpResponseForbidden(b"foreign origin")
        return get_response(request)

    return middleware
