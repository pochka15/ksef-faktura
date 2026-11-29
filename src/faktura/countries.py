"""Country codes: which buyers are in the EU (FA(3) `KodUE` + `NrVatUE`) and country names for the PDF."""

from faktura.i18n import Lang

# Matches `TKodyKrajowUE` in `assets/xsd/FA3.xsd`. Greece is GR in ISO but EL for VAT; XI is Northern Ireland.
EU = (
    "AT",
    "BE",
    "BG",
    "CY",
    "CZ",
    "DK",
    "EE",
    "FI",
    "FR",
    "DE",
    "EL",
    "HR",
    "HU",
    "IE",
    "IT",
    "LV",
    "LT",
    "LU",
    "MT",
    "NL",
    "PL",
    "PT",
    "RO",
    "SK",
    "SI",
    "ES",
    "SE",
    "XI",
)

NAMES = {
    "PL": ("Polska", "Poland"),
    "GB": ("Wielka Brytania", "United Kingdom"),
    "US": ("Stany Zjednoczone", "United States"),
    "CA": ("Kanada", "Canada"),
    "CH": ("Szwajcaria", "Switzerland"),
    "NO": ("Norwegia", "Norway"),
    "UA": ("Ukraina", "Ukraine"),
    "AU": ("Australia", "Australia"),
    "IL": ("Izrael", "Israel"),
    "AE": ("Zjednoczone Emiraty Arabskie", "United Arab Emirates"),
    "SG": ("Singapur", "Singapore"),
    "AT": ("Austria", "Austria"),
    "BE": ("Belgia", "Belgium"),
    "BG": ("Bułgaria", "Bulgaria"),
    "CY": ("Cypr", "Cyprus"),
    "CZ": ("Czechy", "Czechia"),
    "DK": ("Dania", "Denmark"),
    "EE": ("Estonia", "Estonia"),
    "FI": ("Finlandia", "Finland"),
    "FR": ("Francja", "France"),
    "DE": ("Niemcy", "Germany"),
    "GR": ("Grecja", "Greece"),
    "HR": ("Chorwacja", "Croatia"),
    "HU": ("Węgry", "Hungary"),
    "IE": ("Irlandia", "Ireland"),
    "IT": ("Włochy", "Italy"),
    "LV": ("Łotwa", "Latvia"),
    "LT": ("Litwa", "Lithuania"),
    "LU": ("Luksemburg", "Luxembourg"),
    "MT": ("Malta", "Malta"),
    "NL": ("Holandia", "Netherlands"),
    "PT": ("Portugalia", "Portugal"),
    "RO": ("Rumunia", "Romania"),
    "SK": ("Słowacja", "Slovakia"),
    "SI": ("Słowenia", "Slovenia"),
    "ES": ("Hiszpania", "Spain"),
    "SE": ("Szwecja", "Sweden"),
    "XI": ("Irlandia Północna", "Northern Ireland"),
}


def eu_vat_prefix(country: str) -> str | None:
    """EU VAT prefix for an ISO country code, None outside the EU."""
    code = "EL" if country == "GR" else country
    return code if code in EU else None


def is_code(country: str) -> bool:
    """Two uppercase letters, like `GB`."""
    return len(country) == 2 and country.isascii() and country.isupper()


def name(country: str, lang: Lang) -> str:
    """Name as printed on the invoice; the code itself for countries not listed here."""
    pl_en = NAMES.get(country)
    return country if pl_en is None else pl_en[0 if lang == Lang.PL else 1]
