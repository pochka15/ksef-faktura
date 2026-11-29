.PHONY: dist help setup dev start build-web gen test check lint format golden preview scratch
# Vite needs a recent Node; use the version pinned in .nvmrc when nvm is around.
NODE := [ -s "$$HOME/.nvm/nvm.sh" ] && . "$$HOME/.nvm/nvm.sh" >/dev/null && nvm use >/dev/null;
ARGS ?=
# Ports of `make dev` (the API, and Vite which proxies /api to it).
export KSEF_API_PORT ?= 4848
export KSEF_WEB_PORT ?= 4849
# `make dev` works on a scratch data folder (example config, offline: no KSeF, NBP or Keychain). Override to
# work on real data: `make dev KSEF_HOME=~/.config/ksef KSEF_OFFLINE=0`.
SCRATCH := $(CURDIR)/playground/home

help:       ## list targets
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'

setup:      ## python and web dependencies
	uv sync
	$(NODE) cd web && pnpm install --frozen-lockfile

scratch:    ## a scratch data folder with the example config, in playground/home
	@mkdir -p $(SCRATCH) && [ -e $(SCRATCH)/config.json ] || cp examples/config.example.json $(SCRATCH)/config.json

dev: scratch ## Django :4848 + Vite with hot reload :4849 on scratch data, test envs on, offline (open http://localhost:4849)
	KSEF_HOME=$${KSEF_HOME:-$(SCRATCH)} KSEF_OFFLINE=$${KSEF_OFFLINE:-1} $(NODE) mprocs

start: build-web ## build the UI and run ksef on your data (page + terminal menu); ARGS="--test-envs --no-open"
	uv run ksef $(ARGS)

build-web:  ## build the UI into web/dist (served by Django)
	$(NODE) cd web && pnpm build

gen:        ## OpenAPI schema from the pydantic models, then the TypeScript types
	uv run manage.py spectacular --file schema.yml --validate
	$(NODE) cd web && pnpm gen

test:       ## python tests (no network, no Keychain)
	uv run pytest

check:      ## load and validate config.json and every stored invoice in the data folder
	uv run check

lint:       ## ruff, pyright, schema up to date, prettier, eslint, tsc
	uv run ruff check src tests_py
	uv run ruff format --check src tests_py
	uv run basedpyright
	uv run manage.py spectacular --validate | diff -q - schema.yml >/dev/null || (echo "schema.yml is stale: make gen" && exit 1)
	@if [ -f web/package.json ] && grep -q '"typecheck"' web/package.json; then $(NODE) cd web && pnpm format:check && pnpm lint && pnpm typecheck; fi

format:     ## ruff format + prettier
	uv run ruff check --fix -q src tests_py
	uv run ruff format src tests_py
	@if [ -f web/package.json ] && grep -q '"typecheck"' web/package.json; then $(NODE) cd web && pnpm format; fi

golden:     ## rewrite tests/fixtures/golden-fa3*.xml after an intended XML change; review the diff!
	UPDATE_GOLDEN=1 uv run pytest -q tests_py/test_xml.py
	git diff --stat -- tests/fixtures/ || true

preview:    ## render sample PDFs (pl, en, foreign) into ./target/preview
	mkdir -p target/preview
	KSEF_PDF_PREVIEW=target/preview uv run pytest -q tests_py/test_pdf.py
	@echo "open target/preview/sample-pl.pdf"

FILES := src examples tutorials tests/fixtures pyproject.toml uv.lock manage.py schema.yml LICENSE README.md INSTALL_PROMPT.md .python-version

dist: build-web ## dist/ksef.zip: source + built page + INSTALL_PROMPT.md + tutorials, to share
	rm -rf dist/ksef && mkdir -p dist/ksef/web
	git ls-files $(FILES) | rsync -a --files-from=- . dist/ksef/
	cp -R web/dist dist/ksef/web/dist
	cd dist && rm -f ksef.zip && zip -qr ksef.zip ksef
	@echo dist/ksef.zip
