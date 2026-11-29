from faktura.i18n import Lang
from faktura.money import Money
from faktura.words import amount, english, polish


def test_spells_amounts_with_grosze():
    assert amount(Money(1234567), "PLN", Lang.PL) == "dwanaście tysięcy trzysta czterdzieści pięć PLN 67/100"
    assert amount(Money(1234567), "PLN", Lang.EN) == "twelve thousand three hundred forty-five PLN 67/100"


def test_foreign_currencies_spell_the_cents_in_polish():
    assert amount(Money(390500), "EUR", Lang.PL) == "trzy tysiące dziewięćset pięć EUR zero centów"
    assert amount(Money(101), "EUR", Lang.PL) == "jeden EUR jeden cent"
    assert amount(Money(122), "EUR", Lang.PL) == "jeden EUR dwadzieścia dwa centy"
    assert amount(Money(112), "EUR", Lang.PL) == "jeden EUR dwanaście centów"
    assert amount(Money(390500), "EUR", Lang.EN) == "three thousand nine hundred five EUR 00/100"


def test_polish_plural_forms():
    assert polish(1000) == "tysiąc"
    assert polish(2000) == "dwa tysiące"
    assert polish(5000) == "pięć tysięcy"
    assert polish(12_000) == "dwanaście tysięcy"
    assert polish(22_000) == "dwadzieścia dwa tysiące"
    assert polish(1_001_015) == "milion tysiąc piętnaście"
    assert polish(215) == "dwieście piętnaście"
    assert polish(0) == "zero"


def test_english_numbers():
    assert english(1_000_000) == "one million"
    assert english(115) == "one hundred fifteen"
    assert amount(Money(5), "PLN", Lang.EN) == "zero PLN 05/100"
