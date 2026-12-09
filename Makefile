# The CEOL Multiverse.
#
#   make build    the list's files, the site, and the dataset folder, then every check on them,
#                 the exclusions included (needs inputs.toml and the files it names)
#   make test     the unit tests (needs no inputs)
#   make scan     the published text against the local terms file (needs inputs.toml)
#   make check    build, test, scan, and a second build into a temporary folder that must give
#                 the same bytes
#   make preview  serve dist/site at http://localhost:8765
#   make clean    remove dist/

PY ?= python3
INPUTS ?= inputs.toml
OUT ?= dist

.PHONY: build data site hf verify test scan check reproduce preview clean

build: data site hf verify

data:
	$(PY) -m multiverse data --inputs $(INPUTS) --out $(OUT)

site:
	$(PY) -m multiverse site --out $(OUT)

hf:
	$(PY) -m multiverse hf --out $(OUT)

verify:
	$(PY) -m multiverse check --inputs $(INPUTS) --out $(OUT)

test:
	$(PY) -m pytest -q tests

scan:
	$(PY) -m multiverse scan --inputs $(INPUTS) --out $(OUT)

reproduce:
	rm -rf $(OUT)/reproduce
	$(PY) -m multiverse data --inputs $(INPUTS) --out $(OUT)/reproduce
	cmp $(OUT)/data/SHA256SUMS $(OUT)/reproduce/data/SHA256SUMS
	cmp $(OUT)/data/NOTICES.md $(OUT)/reproduce/data/NOTICES.md
	cmp $(OUT)/data/manifest.json $(OUT)/reproduce/data/manifest.json
	rm -rf $(OUT)/reproduce
	@echo "ok  a second build gave the same bytes"

check: build test scan reproduce

preview:
	$(PY) -m http.server 8765 --directory $(OUT)/site

clean:
	rm -rf $(OUT)
