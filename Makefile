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

PY ?= .venv/bin/python
PORT ?= 8123
DB ?= /tmp/lab-demo.sqlite

.PHONY: install run test cover lint fix gates all

install:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev]"

run:
	POSTURE_AI_LAB_DB=$(DB) PORT=$(PORT) POSTURE_AI_LAB_HOST=0.0.0.0 \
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

all: lint gates cover
