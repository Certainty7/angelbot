PYTHON ?= python3
VENV_PY := $(if $(wildcard /tmp/angelbot-venv/bin/python),/tmp/angelbot-venv/bin/python,$(PYTHON))
OWNER_ID ?= 42

.PHONY: help lint compile test gate probes secrets website-data diagrams check

help:
	@echo "AngelBot development targets:"
	@echo "  make check         Run lint, compile, secrets, gate, probes, website-data check, and tests"
	@echo "  make lint          Run ruff across bot.py, angel/, cogs/, tools/, and tests/"
	@echo "  make compile       Byte-compile all Python modules"
	@echo "  make test          Run pytest unit and integration suite"
	@echo "  make gate          Run offline startup self-test (50 checks)"
	@echo "  make probes        Run offline security and Arabic recall probes"
	@echo "  make secrets       Scan working tree and git history for secret patterns"
	@echo "  make website-data  Verify website command JSON matches cog definitions"
	@echo "  make diagrams      Regenerate static SVG architecture and pipeline figures"

lint:
	$(VENV_PY) -m ruff check bot.py angel cogs tools tests

compile:
	$(VENV_PY) -m compileall -q bot.py angel cogs tools tests

test:
	PYTHONPATH=. ANGEL_OWNER_ID=$(OWNER_ID) $(VENV_PY) -m pytest -q

gate:
	PYTHONPATH=. ANGEL_OWNER_ID=$(OWNER_ID) $(VENV_PY) tools/selftest.py

probes:
	PYTHONPATH=. ANGEL_OWNER_ID=$(OWNER_ID) $(VENV_PY) tools/security_probe.py
	PYTHONPATH=. ANGEL_OWNER_ID=$(OWNER_ID) $(VENV_PY) tools/recall_probe.py

secrets:
	$(VENV_PY) scripts/scan_secrets.py

website-data:
	$(VENV_PY) tools/website-data-generator/generate.py --check

diagrams:
	$(VENV_PY) tools/design/gen_architecture.py
	$(VENV_PY) tools/design/gen_pipeline.py

check: lint compile secrets gate probes website-data test
