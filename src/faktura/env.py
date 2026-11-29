"""The KSeF environments an invoice can be sent to."""

from enum import StrEnum


class Env(StrEnum):
    TEST = "test"  # shared, public: fake NIPs, anyone can log in, data is wiped
    DEMO = "demo"  # pre-production: real login, no legal effect
    PROD = "prod"  # the real thing: invoices sent here are legally issued

    @classmethod
    def _missing_(cls, value):
        text = str(value).strip().lower()
        found = {"test": cls.TEST, "te": cls.TEST, "demo": cls.DEMO, "prod": cls.PROD, "production": cls.PROD}
        if text not in found:
            raise ValueError(f"environment '{value}': use test, demo or prod")
        return found[text]

    @property
    def api_url(self) -> str:
        return {
            Env.TEST: "https://api-test.ksef.mf.gov.pl/v2",
            Env.DEMO: "https://api-demo.ksef.mf.gov.pl/v2",
            Env.PROD: "https://api.ksef.mf.gov.pl/v2",
        }[self]

    @property
    def web_app_url(self) -> str:
        """The Ministry's web app ("Aplikacja Podatnika") where tokens are generated."""
        return {
            Env.TEST: "https://ap-test.ksef.mf.gov.pl",
            Env.DEMO: "https://ap-demo.ksef.mf.gov.pl",
            Env.PROD: "https://ap.ksef.mf.gov.pl",
        }[self]
