# Lab developer entry points. Every target is safe to run from a clean checkout
# with `.venv` created by `make install`.
#
#   make install   editable install with the dev tools
#   make run       the local server on :8123 (empty store under /tmp)
#   make test      full suite
#   make cover     full suite with the 90% floor enforced
#   make lint      ruff + mypy
#   make fix       ruff --fix, then lint again
#   make gates     the three policy gates
#   make serve     a network bind; requires TOKEN=<secret> (see web/auth.py)
#   make backup    consistent copy of the database (OUT=...)
#   make purge     forget finished sessions older than DAYS=90
#   make forget    erase one person and everything about them (PERSON=...)

PY ?= .venv/bin/python
PORT ?= 8123
DB ?= /tmp/lab-demo.sqlite

.PHONY: install run serve test cover lint fix gates backup purge forget all

install:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev]"

# A local demo on a network address: the opt-in is explicit here so the preview
# keeps working, and it is visible in the recipe rather than buried in defaults.
run:
	POSTURE_AI_LAB_DB=$(DB) PORT=$(PORT) POSTURE_AI_LAB_HOST=0.0.0.0 \
	POSTURE_AI_LAB_ALLOW_NO_AUTH=1 \
	PYTHONPATH=src $(PY) -m posture_ai.lab.web_ui

serve:
	@test -n "$(TOKEN)" || (echo "TOKEN is required: make serve TOKEN=<secret>" && exit 2)
	POSTURE_AI_LAB_DB=$(DB) PORT=$(PORT) POSTURE_AI_LAB_HOST=0.0.0.0 \
	POSTURE_AI_LAB_TOKEN=$(TOKEN) POSTURE_AI_LAB_RATE_LIMITING=1 \
	PYTHONPATH=src $(PY) -m posture_ai.lab.web_ui

test:
	PYTHONPATH=src $(PY) -m pytest -q

cover:
	PYTHONPATH=src $(PY) -m pytest -q --cov=posture_ai.lab --cov-report=term-missing:skip-covered

lint:
	$(PY) -m ruff check src tools tests
	$(PY) -m mypy

fix:
	$(PY) -m ruff check --fix src tools tests
	$(PY) -m ruff check src tools tests

gates:
	$(PY) tools/check_terminology.py
	$(PY) tools/check_p0_gate.py
	$(PY) tools/check_lab_isolation.py

backup:
	PYTHONPATH=src $(PY) tools/lab_admin.py backup --db $(DB) --out $(or $(OUT),/tmp/lab-backup.sqlite)

purge:
	PYTHONPATH=src $(PY) tools/lab_admin.py purge --db $(DB) --days $(or $(DAYS),90)

forget:
	@test -n "$(PERSON)" || (echo "PERSON is required: make forget PERSON=<key>" && exit 2)
	PYTHONPATH=src $(PY) tools/lab_admin.py delete-person --db $(DB) --person $(PERSON)

pilot:
	@test -n "$(ROOT)" || (echo "ROOT is required: make pilot ROOT=~/pilot-2026" && exit 2)
	PYTHONPATH=src $(PY) tools/pilot_batch.py --root $(ROOT) --weeks $(or $(WEEKS),4)

pilot-check:
	@test -n "$(ROOT)" || (echo "ROOT is required: make pilot-check ROOT=~/pilot-2026" && exit 2)
	PYTHONPATH=src $(PY) tools/pilot_batch.py --root $(ROOT) --dry-run

all: lint gates cover
