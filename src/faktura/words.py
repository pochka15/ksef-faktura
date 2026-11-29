"""The "Słownie" line: an amount spelled out, `dwanaście tysięcy ... PLN 67/100`."""

from faktura.i18n import Lang
from faktura.money import Money


def amount(money: Money, currency: str, lang: Lang) -> str:
    """`... PLN 67/100`; in another currency, Polish spells the cents too (`... EUR zero centów`)."""
    value = int(money)
    zloty = abs(value) // 100 * (1 if value >= 0 else -1)  # truncates toward zero
    grosze = value - zloty * 100
    whole = polish(zloty) if lang == Lang.PL else english(zloty)
    if lang == Lang.PL and currency != "PLN":
        if grosze == 1:
            form = "cent"
        elif 2 <= grosze % 10 <= 4 and not 12 <= grosze % 100 <= 14:
            form = "centy"
        else:
            form = "centów"
        return f"{whole} {currency} {polish(grosze)} {form}"
    return f"{whole} {currency} {grosze:02d}/100"


_PL_UNITS = (
    "zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć", "dziesięć",
    "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście", "szesnaście", "siedemnaście",
    "osiemnaście", "dziewiętnaście",
)  # fmt: skip
_PL_TENS = (
    "", "", "dwadzieścia", "trzydzieści", "czterdzieści", "pięćdziesiąt", "sześćdziesiąt", "siedemdziesiąt",
    "osiemdziesiąt", "dziewięćdziesiąt",
)  # fmt: skip
_PL_HUNDREDS = (
    "", "sto", "dwieście", "trzysta", "czterysta", "pięćset", "sześćset", "siedemset", "osiemset", "dziewięćset",
)  # fmt: skip
# (one, two-to-four, five-and-more) forms for each power of a thousand.
_PL_SCALES = (
    ("tysiąc", "tysiące", "tysięcy"),
    ("milion", "miliony", "milionów"),
    ("miliard", "miliardy", "miliardów"),
)


def polish(n: int) -> str:
    if n == 0:
        return _PL_UNITS[0]
    words: list[str] = []
    for i, group in reversed(list(enumerate(_groups(n)))):
        if group == 0:
            continue
        if i == 0:
            words.append(_polish_below_thousand(group))
            continue
        one, few, many = _PL_SCALES[i - 1]
        if group == 1:
            words.append(one)
            continue
        form = few if 2 <= group % 10 <= 4 and not 12 <= group % 100 <= 14 else many
        words.append(f"{_polish_below_thousand(group)} {form}")
    return " ".join(words)


def _polish_below_thousand(n: int) -> str:
    words: list[str] = []
    hundreds, rest = divmod(n, 100)
    if hundreds > 0:
        words.append(_PL_HUNDREDS[hundreds])
    if rest >= 20:
        words.append(_PL_TENS[rest // 10])
        if rest % 10 > 0:
            words.append(_PL_UNITS[rest % 10])
    elif rest > 0:
        words.append(_PL_UNITS[rest])
    return " ".join(words)


_EN_UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
)  # fmt: skip
_EN_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_EN_SCALES = ("thousand", "million", "billion")


def english(n: int) -> str:
    if n == 0:
        return _EN_UNITS[0]
    words: list[str] = []
    for i, group in reversed(list(enumerate(_groups(n)))):
        if group == 0:
            continue
        text = _english_below_thousand(group)
        words.append(text if i == 0 else f"{text} {_EN_SCALES[i - 1]}")
    return " ".join(words)


def _english_below_thousand(n: int) -> str:
    words: list[str] = []
    hundreds, rest = divmod(n, 100)
    if hundreds > 0:
        words.append(f"{_EN_UNITS[hundreds]} hundred")
    if rest >= 20:
        tens = _EN_TENS[rest // 10]
        words.append(tens if rest % 10 == 0 else f"{tens}-{_EN_UNITS[rest % 10]}")
    elif rest > 0:
        words.append(_EN_UNITS[rest])
    return " ".join(words)


def _groups(n: int) -> list[int]:
    """Splits into thousands, least significant first: 12345 -> [345, 12]."""
    out = []
    while n > 0:
        n, group = divmod(n, 1000)
        out.append(group)
    return out
