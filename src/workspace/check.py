"""`uv run check`: loads config.json and every stored invoice and prints load errors and problems; exits 1 on
any (warnings are printed too but do not fail). Run it after every hand edit of the data folder."""

from __future__ import annotations

import sys

from faktura import validate
from workspace.store import load_invoice, read
from workspace.workspace import Workspace


def check(ws: Workspace) -> tuple[list[str], list[str], int]:
    """`(problems, warnings, invoices checked)`."""
    problems: list[str] = []
    warnings: list[str] = []
    try:
        problems += [f"config.json: {p}" for p in ws.config().problems()]
    except ValueError as e:
        problems.append(str(e))
    dirs = ws.invoice_dirs()
    for folder in dirs:
        label = f"invoices/{folder.name}"
        try:
            invoice = load_invoice(folder / "invoice.json")
            result = validate.check(invoice, ws.today)
            problems += [f"{label}: {e}" for e in result.errors]
            warnings += [f"{label}: {w}" for w in result.warnings]
            validate.xsd(read(folder / "invoice.xml"))
        except ValueError as e:
            problems.append(f"{label}: {e}")
    return problems, warnings, len(dirs)


def main() -> None:
    ws = Workspace()
    problems, warnings, count = check(ws)
    for w in warnings:
        print(f"warning: {w}")
    for p in problems:
        print(p)
    if problems:
        sys.exit(1)
    print(f"ok · config and {count} invoice(s) in {ws.home}")


if __name__ == "__main__":
    main()
