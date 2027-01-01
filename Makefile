PYTHON_VERSION := $(shell cat .python-version)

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

.PHONY: golden-aufnehmen
golden-aufnehmen:
	PYTHONPATH=src .venv/bin/python scripts/golden_aufnehmen.py
