"""`config.json`: who you are (seller), whom you invoice (buyers) and a few defaults. Edited by hand.
Pure: `parse` takes the text, reading and writing the file is the caller's job."""

from __future__ import annotations

import json
from pathlib import PurePath
from typing import Any

from pydantic import ConfigDict, Field, ValidationError

from faktura import ids, validate
from faktura.env import Env
from faktura.i18n import Lang
from faktura.model import Model, Party, Seller


class ConfigError(ValueError):
    pass


class Buyer(Party):
    """A buyer in config.json: the party as printed on invoices, plus defaults for invoices to it."""

    currency: str | None = (
        None  # currency of invoices to this buyer, e.g. `EUR`; default: top-level `currency`
    )

    def party(self) -> Party:
        return Party.model_validate(self.model_dump(exclude={"currency"}))


class Config(Model):
    model_config = ConfigDict(populate_by_name=True)

    seller: Seller
    buyers: dict[str, Buyer]  # by a short key, e.g. `client`; the page shows them in a list
    default_buyer: str | None = None
    language: Lang = Lang.PL
    payment_days: int = 7
    currency: str = "PLN"  # invoice currency unless the buyer has its own
    place_of_issue: str | None = None  # `P_1M`, optional on invoices
    output_dir: str | None = None  # where PDFs go; `~` works. Default: `~/Desktop`
    editor: str | None = None  # command to edit files with, e.g. `vim` or `code --wait`
    # Removed: the environment is chosen for each send/fetch. Read only to warn; never written back.
    legacy_ksef_env: Any = Field(default=None, alias="ksef_env", exclude=True)
    test_nip: str | None = None  # fake NIP you log into the public test environment with

    @classmethod
    def parse(cls, text: str) -> tuple[Config, str | None]:
        """Parses, retrying with straight quotes if TextEdit's smart quotes broke the JSON. The second value
        is the repaired text, to be saved back."""
        try:
            return cls._load(text), None
        except ConfigError as first:
            straight = (
                text.replace("“", '"').replace("”", '"').replace("„", '"').replace("‘", "'").replace("’", "'")
            )
            if straight != text:
                try:
                    return cls._load(straight), straight
                except ConfigError:
                    pass
            raise first from None

    @classmethod
    def _load(cls, text: str) -> Config:
        try:
            return cls.model_validate(json.loads(text))
        except json.JSONDecodeError as e:
            raise ConfigError(f"config.json: {e}") from None
        except ValidationError as e:
            reasons = "; ".join(
                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" if err["loc"] else err["msg"]
                for err in e.errors()
            )
            raise ConfigError(f"config.json: {reasons}") from None

    def to_json(self) -> str:
        """As saved back: unset optionals of the parties left out, `ksef_env` never written."""

        def trim(party: dict[str, Any]) -> dict[str, Any]:
            return {k: v for k, v in party.items() if v is not None and not (k == "nip" and v == "")}

        data = self.model_dump(mode="json")
        data["seller"] = trim(data["seller"])
        data["buyers"] = {k: trim(b) for k, b in data["buyers"].items()}
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    def problems(self) -> list[str]:
        """Typos in the config that would end up on every invoice."""
        out: list[str] = []
        parties = [("seller", self.seller, False)]
        parties += [(f"buyer '{k}'", self.buyers[k], True) for k in self.buyer_keys()]
        for who, party, buyer in parties:
            out += validate.identity(who, party, buyer)[0]
        if not ids.account_is_valid(self.seller.bank_account):
            out.append(
                f"seller: bank account '{self.seller.bank_account}' is not a valid Polish account number"
            )
        if self.default_buyer is not None and self.default_buyer not in self.buyers:
            out.append(f"default_buyer '{self.default_buyer}' is not in buyers")
        if self.test_nip is not None and not ids.nip_is_valid(self.test_nip):
            out.append("test_nip fails the checksum; run `ksef test-nip` for a new one")
        if self.legacy_ksef_env is not None:
            out.append("ksef_env is no longer used; delete that line")
        return out

    def buyer(self, key: str | None = None) -> tuple[str, Party]:
        """The buyer for `key`, else the default one, else the only one."""
        if key is None:
            key = self.default_buyer
        if key is None and len(self.buyers) == 1:
            key = next(iter(self.buyers))
        if key is None:
            raise ConfigError(f"which buyer? one of: {', '.join(self.buyer_keys())}")
        found = self.buyers.get(key)
        if found is None:
            raise ConfigError(f"no buyer '{key}' in config (have: {', '.join(self.buyer_keys())})")
        return key, found.party()

    def currency_for(self, key: str) -> str:
        """Currency for invoices to `key`: the buyer's own, else the default."""
        found = self.buyers.get(key)
        return found.currency if found is not None and found.currency is not None else self.currency

    def buyer_keys(self) -> list[str]:
        return sorted(self.buyers)

    def output_path(self, home: PurePath) -> PurePath:
        """Where PDFs go, with `~` resolved against `home`."""
        folder = self.output_dir if self.output_dir is not None else "~/Desktop"
        if folder.startswith("~/"):
            return home / folder[2:]
        return home if folder == "~" else PurePath(folder)

    def context_nip(self, env: Env) -> str:
        """The NIP KSeF sees us as: a fake one on the shared test environment, the real one elsewhere."""
        if env == Env.TEST:
            if self.test_nip is None:
                raise ConfigError("no test_nip in config yet: run `ksef test-nip` (see tutorials/02)")
            return self.test_nip
        return self.seller.nip


parse = Config.parse
