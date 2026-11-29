"""Structural comparison of two FA(3) invoices: "is my generated XML shaped like the ones I sent before?"
Values that legitimately change every month (dates, number, amounts) are listed separately."""

from __future__ import annotations

from dataclasses import dataclass, field

import lxml.etree as etree

# Leaves that are expected to differ between two monthly invoices.
VARYING = (
    "Faktura/Naglowek/DataWytworzeniaFa",
    "Faktura/Naglowek/SystemInfo",
    "Faktura/Fa/P_1",
    "Faktura/Fa/P_2",
    "Faktura/Fa/P_6",
    "Faktura/Fa/P_13_",
    "Faktura/Fa/P_14_",
    "Faktura/Fa/P_15",
    "Faktura/Fa/FaWiersz/P_8B",
    "Faktura/Fa/FaWiersz/P_11",
    "Faktura/Fa/FaWiersz/P_7",
    "Faktura/Fa/FaWiersz/P_9A",
    "Faktura/Fa/FaWiersz/NrWierszaFa",
    "Faktura/Fa/FaWiersz/KursWaluty",
    "Faktura/Fa/Platnosc/TerminPlatnosci/Termin",
    "Faktura/Fa/Rozliczenie/DoZaplaty",
)


class XmlError(ValueError):
    """The text is not well-formed XML."""


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


class _Leaves:
    """Parser target collecting `(path, value)`; an element with neither text nor children yields `""`."""

    def __init__(self) -> None:
        self.out: list[tuple[str, str]] = []
        self.stack: list[str] = []
        self._text: list[str] = []
        self._has_content: list[bool] = []

    def _flush(self) -> None:
        text = "".join(self._text).strip()
        self._text = []
        if text and self.stack:
            self.out.append(("/".join(self.stack), text))
            self._has_content[-1] = True

    def start(self, tag: str, attrib: dict[str, str]) -> None:
        self._flush()
        if self._has_content:
            self._has_content[-1] = True
        self.stack.append(_local(tag))
        self._has_content.append(False)
        path = "/".join(self.stack)
        for key, value in attrib.items():
            self.out.append((f"{path}@{_local(key)}", value))

    def end(self, tag: str) -> None:
        self._flush()
        if not self._has_content.pop():
            self.out.append(("/".join(self.stack), ""))
        self.stack.pop()

    def data(self, data: str) -> None:
        self._text.append(data)

    def close(self) -> list[tuple[str, str]]:
        return self.out


def leaves(xml: str) -> list[tuple[str, str]]:
    """Every text leaf and attribute as `(path, value)`; namespaces are dropped, repeated elements share a path."""
    target = _Leaves()
    parser = etree.XMLParser(target=target, resolve_entities=False, no_network=True)
    try:
        return etree.fromstring(xml.encode("utf-8"), parser)
    except etree.XMLSyntaxError as e:
        raise XmlError(f"XML error at line {e.lineno}: {e.msg}") from None


@dataclass
class Comparison:
    missing: list[str] = field(default_factory=list)  # in the reference, absent from ours
    extra: list[str] = field(default_factory=list)  # in ours, absent from the reference
    # Same path, different value, on a field that normally stays the same month to month: (path, ours, theirs).
    different: list[tuple[str, str, str]] = field(default_factory=list)
    # Changed as expected (dates, number, amounts).
    varying: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def is_consistent(self) -> bool:
        return not (self.missing or self.extra or self.different)

    def render(self) -> str:
        out: list[str] = []
        if self.is_consistent:
            out.append("same structure and same fixed values as the reference")
        if self.missing:
            out.append("only in the reference (consider adding):")
            out += [f"  - {p}" for p in self.missing]
        if self.extra:
            out.append("only in ours:")
            out += [f"  + {p}" for p in self.extra]
        if self.different:
            out.append("different values on fields that usually stay the same:")
            out += [f"  ~ {p}: ours '{ours}', reference '{theirs}'" for p, ours, theirs in self.different]
        if self.varying:
            out.append(f"{len(self.varying)} per-invoice values differ as expected (dates, number, amounts)")
        return "\n".join(out)


def compare(ours: str, reference: str) -> Comparison:
    mine = _grouped(leaves(ours))
    theirs = _grouped(leaves(reference))
    c = Comparison()
    for path in sorted(mine.keys() | theirs.keys()):
        a, b = mine.get(path), theirs.get(path)
        if a is not None and b is None:
            c.extra.append(path)
        elif a is None and b is not None:
            c.missing.append(path)
        elif a is not None and b is not None and a != b:
            entry = (path, " | ".join(a), " | ".join(b))
            (c.varying if path.startswith(VARYING) else c.different).append(entry)
    return c


def _grouped(items: list[tuple[str, str]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path, value in items:
        out.setdefault(path, []).append(value)
    return out
