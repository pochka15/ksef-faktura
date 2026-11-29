# ksef

Polish invoices: PDF (Typst, `src/faktura/assets/invoice.typ`) + FA(3) XML + KSeF API 2.0. Python core, Django REST
layer, React + shadcn UI. Errors are `ValueError`s whose message the user reads. `make test` / `make lint` must pass,
no network. Run `uv run check` after touching the data folder or example config.

```plaintext
src/faktura/     pure core: pydantic models + functions (money, model, config, draft, validate, xml, pdf, inspect). No IO
src/ksef_api/    network: KSeF client + crypto (Transport protocol, FakeTransport for tests), NBP rate lookup
src/workspace/   the only code touching disk and Keychain: store, ops (generate/send/fetch/compare), JSON jobs,
                 `ksef` and `check` commands (cli.py, check.py)
src/server/      Django + DRF glue: api.py (plain functions Workspace, Req -> Reply), wire.py, urls.py, schema.yml
web/             React 19, Vite, shadcn (base-nova), Tailwind v4, TanStack Query; types generated from schema.yml
tests_py/        pytest, hermetic (temp KSEF_HOME, offline, fake transports); tests/fixtures/ has the golden XML
```

- Endpoint recipe: models in `wire.py`, function in `api.py`, one route row in `urls.py`, a test in
  `tests_py/test_api.py`, then `make gen` (schema.yml + `web/src/lib/schema.d.ts`; never hand-edit them).
- `make dev` (API :4848 + Vite :4849, offline scratch data in `playground/home`), `make start` (build + serve on
  :4851), `make lint`, `make dist` (zip to share). Node from `.nvmrc` via nvm (the default node here is 16), pnpm.
- The page offers only KSeF prod; `ksef --test-envs` (env `KSEF_TEST_ENVS=1`) adds test and demo, enforced in the
  API. JSON jobs (`ksef run`) always need an explicit `env`. No keyboard shortcuts in the UI.
- Never send anything to KSeF (any environment), call NBP, or read the Keychain without the user asking in this
  conversation. `ksef run` with `{"action":"send"}` and no `confirm` is safe: it only returns the plan. When trying
  the page, use a scratch `KSEF_HOME` with `examples/config.example.json` and `KSEF_OFFLINE=1`, never the user's data.
- Real personal data (NIP, bank account, addresses) lives in `~/.config/ksef/config.json`, never in this repo.
  Fixtures and examples use fake data (`5265877635`, `1111111111`, account `61 1090 1014 0000 0712 1981 2874`).
- Changing `src/faktura/xml.py` changes what KSeF receives: run `make golden`, show the user the diff of
  `tests/fixtures/golden-fa3.xml` (PLN, Polish buyer), `golden-fa3-eur-np.xml` (EUR, np I, UK buyer) and
  `golden-fa3-kor.xml` (a correction: KOR, StanPrzed rows, negative sums), and keep `validate.xsd` passing. Element
  order must follow `src/faktura/assets/xsd/FA3.xsd`.
- API reference: https://api-test.ksef.mf.gov.pl/docs/v2 (OpenAPI), changelog
  https://github.com/CIRFMF/ksef-api/blob/main/api-changelog.md, docs https://github.com/CIRFMF/ksef-docs.
- `INSTALL_PROMPT.md` is run by other people's Claude: keep its JSON actions, file paths and steps in sync with
  `src/workspace/job.py`, `src/workspace/cli.py` and the tutorials. `make dist` zips it with the source.
- Tutorials in `tutorials/` are user-facing; keep them in sync with the page (`web/src/`), the commands in
  `cli.py` and the JSON actions in `job.py`.
- Conventions: pydantic models `extra="forbid"`; web: arrow functions, shadcn components first, never hand-edit
  `web/src/components/ui/`, theme tokens instead of palette colours.
