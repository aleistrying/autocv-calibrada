# Thin wrapper; the real logic is in scripts/dev.py (works without make on Windows).
PY ?= python3
.PHONY: up down logs setup doctor db seed api web dev test eval train
up down logs setup doctor db seed api web dev test eval train:
	$(PY) scripts/dev.py $@
