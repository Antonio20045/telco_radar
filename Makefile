PYTHON_VERSION := $(shell cat .python-version)
PYTHON ?= .venv/bin/python

# Jeder umgezogene Bereich kommt hier dazu: Ordner und seine Tests.
BEREICHE := \
  src/telco_radar/lieferzeit \
  src/telco_radar/aktionen \
  src/telco_radar/meldungen \
  src/telco_radar/preise/__init__.py \
  src/telco_radar/preise/abgleich.py \
  src/telco_radar/preise/congstar.py \
  src/telco_radar/preise/lesen.py \
  src/telco_radar/preise/neu_berechnen.py \
  src/telco_radar/preise/o2.py \
  src/telco_radar/preise/tageslauf.py \
  src/telco_radar/preise/tarifwelt.py \
  src/telco_radar/preise/vodafone.py \
  src/telco_radar/preise/zeilen.py \
  src/telco_radar/preise/zusammenfuehren.py
BEREICHSTESTS := \
  tests/test_lieferzeit.py \
  tests/test_aktionen.py \
  tests/test_meldungen_sammeln.py \
  tests/test_meldungen_bewerten.py \
  tests/test_meldungen_einordnung.py \
  tests/test_meldungen_redaktion.py \
  tests/test_preise_abgleich.py

.PHONY: venv
venv:
	python$(PYTHON_VERSION) -m venv .venv
	.venv/bin/pip install -q -r requirements-dev.txt
	git config blame.ignoreRevsFile .git-blame-ignore-revs

.PHONY: browser
browser:
	.venv/bin/python -m playwright install chromium

.PHONY: einrichten
einrichten: venv browser

.PHONY: pruefen
pruefen:
	PYTHONPATH=src .venv/bin/python -m pytest -q

.PHONY: stil
stil:
	$(PYTHON) -m ruff check $(BEREICHE) $(BEREICHSTESTS)
	$(PYTHON) -m ruff format --check $(BEREICHE) $(BEREICHSTESTS)

.PHONY: typen
typen:
	$(PYTHON) -m mypy --follow-imports=silent $(BEREICHE)

.PHONY: importe
importe:
	PYTHONPATH=src $(PYTHON) -c "from importlinter.cli import lint_imports_command as c; c()"

.PHONY: golden-aufnehmen
golden-aufnehmen:
	PYTHONPATH=src .venv/bin/python scripts/golden_aufnehmen.py
