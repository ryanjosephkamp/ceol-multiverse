# The CEOL Multiverse.
#
#   make build      build and check the files, the site, and the dataset folder (needs inputs.toml)
#   make test       run the unit tests (needs no inputs)
#   make scan       check the published text against the local terms file (needs inputs.toml)
#   make notices    copy the built NOTICES.md to the repository after reviewing the changes
#   make reproduce  rebuild the data and compare all six files byte for byte
#   make check      build, test, scan, and reproduce
#   make preview    serve dist/site at http://localhost:8765
#   make clean      remove dist/

PY ?= python3
INPUTS ?= inputs.toml
OUT ?= dist

.PHONY: build data site hf verify test scan notices check reproduce preview clean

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

notices:
	cp $(OUT)/data/NOTICES.md NOTICES.md

reproduce:
	rm -rf $(OUT)/reproduce
	$(PY) -m multiverse data --inputs $(INPUTS) --out $(OUT)/reproduce
	cmp $(OUT)/data/words.txt $(OUT)/reproduce/data/words.txt
	cmp $(OUT)/data/words.txt.gz $(OUT)/reproduce/data/words.txt.gz
	cmp $(OUT)/data/words.parquet $(OUT)/reproduce/data/words.parquet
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
