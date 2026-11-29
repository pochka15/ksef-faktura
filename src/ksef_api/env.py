"""KSeF environments: the enum lives in the core; here only its URLs are looked up."""

from faktura.env import Env


def parse_env(text: str) -> Env:
    return Env(text)


def api_url(env: Env) -> str:
    return env.api_url


def web_app_url(env: Env) -> str:
    return env.web_app_url
