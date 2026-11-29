"""Serves the Django app in a background thread of this process (`ksef` keeps the terminal menu meanwhile)."""

import logging
import os
import socketserver
from threading import Thread

from django.core.servers.basehttp import WSGIRequestHandler, WSGIServer


class _Threaded(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


def start(port: int = 0, test_envs: bool = False) -> tuple[str, WSGIServer]:
    """Binds 127.0.0.1 (a random free port when `port` is 0), starts serving, returns `(url, server)`."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server.settings")
    os.environ["KSEF_TEST_ENVS"] = "1" if test_envs else "0"
    from django.core.wsgi import get_wsgi_application

    app = get_wsgi_application()
    logging.getLogger("django.server").setLevel(logging.WARNING)  # keep the menu readable
    httpd = _Threaded(("127.0.0.1", port), WSGIRequestHandler)
    httpd.set_app(app)  # pyright: ignore[reportArgumentType]
    Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_port}/", httpd
