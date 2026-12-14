# Thin wrapper over tasks.py, which also works where make is not installed.
PYTHON ?= python

.PHONY: setup dev serve seed solve-demo build test lint e2e
setup dev serve seed solve-demo build test lint e2e:
	$(PYTHON) tasks.py $@
