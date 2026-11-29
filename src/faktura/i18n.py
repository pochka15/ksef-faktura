"""Invoice language and the printed labels. The KSeF XML is the same for both; only the PDF changes."""

from enum import StrEnum


class Lang(StrEnum):
    PL = "pl"
    EN = "en"

    @classmethod
    def _missing_(cls, value):
        text = str(value).strip().lower()
        return {"pl": cls.PL, "polish": cls.PL, "en": cls.EN, "english": cls.EN}.get(text)

    @property
    def code(self) -> str:
        return self.value

    @property
    def file_word(self) -> str:
        """File name stem of the PDF: `Faktura 1-09-2026`, `Invoice 1-09-2026`."""
        return "Faktura" if self is Lang.PL else "Invoice"

    def labels(self) -> dict[str, str]:
        """The printed labels, by key, for the template."""
        column = 1 if self is Lang.PL else 2
        return {row[0]: row[column] for row in _LABELS}


_LABELS = (
    ("title", "Faktura", "Invoice"),
    ("number", "Nr", "No."),
    ("issue_date", "Data wystawienia", "Issue date"),
    ("sale_date", "Data sprzedaży", "Date of sale"),
    ("place", "Miejsce wystawienia", "Place of issue"),
    ("seller", "Sprzedawca", "Seller"),
    ("buyer", "Nabywca", "Buyer"),
    ("address", "Adres", "Address"),
    ("nip", "NIP", "Tax ID (NIP)"),
    ("phone", "Numer telefonu", "Phone"),
    ("email", "E-mail", "E-mail"),
    ("payment_method", "Sposób płatności", "Payment method"),
    ("transfer", "Przelew", "Bank transfer"),
    ("due", "Termin płatności", "Payment due"),
    ("bank", "Bank", "Bank"),
    ("account", "Numer konta", "Account number"),
    ("lp", "Lp.", "No."),
    ("name", "Nazwa", "Description"),
    ("qty", "Ilość", "Qty"),
    ("unit", "Jm", "Unit"),
    ("net_price", "Cena netto", "Net price"),
    ("net_value", "Wartość netto", "Net amount"),
    ("vat_rate", "Stawka VAT", "VAT rate"),
    ("vat_amount", "Kwota VAT", "VAT amount"),
    ("gross", "Wartość brutto", "Gross amount"),
    ("total", "Razem:", "Total:"),
    ("including", "W tym", "Including"),
    ("to_pay", "Razem do zapłaty", "Total due"),
    ("paid", "Zapłacono", "Paid"),
    ("remaining", "Pozostało do zapłaty", "Balance due"),
    ("in_words", "Słownie", "In words"),
    (
        "sig_issuer",
        "imię, nazwisko i podpis osoby upoważnionej do wystawienia dokumentu",
        "name and signature of the person authorised to issue the document",
    ),
    ("ksef_number", "Numer KSeF", "KSeF number"),
    ("title_correction", "Faktura korygująca", "Correcting invoice"),
    ("corrects", "Dotyczy faktury nr", "Corrects invoice no."),
    ("of_date", "z dnia", "of"),
    ("reason", "Przyczyna korekty", "Reason for correction"),
    ("buyer_before", "Dane nabywcy przed korektą", "Buyer before correction"),
    ("before", "Przed korektą", "Before correction"),
    ("after", "Po korekcie", "After correction"),
    ("difference", "Różnica:", "Difference:"),
    ("to_refund", "Do zwrotu", "To be refunded"),
    ("tax_id", "Numer identyfikacji podatkowej", "Tax ID"),
    ("swift", "SWIFT", "SWIFT"),
    ("page", "Strona", "Page"),
    ("of", "z", "of"),
)
