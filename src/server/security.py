from django.http import HttpRequest, HttpResponse, HttpResponseForbidden

LOCAL = ("http://localhost:", "http://127.0.0.1:", "http://[::1]:")


def same_origin(get_response):
    """A browser `Origin`, if sent, must be a local page: with `ALLOWED_HOSTS` this is the CSRF and DNS-rebinding
    defence, since there is no auth."""

    def middleware(request: HttpRequest) -> HttpResponse:
        origin = request.META.get("HTTP_ORIGIN")
        if origin and not origin.startswith(LOCAL):
            return HttpResponseForbidden(b"foreign origin")
        return get_response(request)

    return middleware
