.PHONY: check test test-cov lint security mutate explain backup restore

PYTHON ?= python

check:
	$(PYTHON) manage.py check
	$(PYTHON) -m ruff check .
	$(PYTHON) -m black --check .
	$(PYTHON) -m mypy apps config
	npm test

test:
	$(PYTHON) -m pytest -m "not slow"

test-cov:
	$(PYTHON) -m pytest -m "not slow" --cov=apps --cov-report=term-missing --cov-fail-under=85

security:
	$(PYTHON) -m bandit -r apps config -c .bandit
	$(PYTHON) -m pip_audit -r requirements.lock

mutate:
	mutmut run --paths-to-mutate=apps/game/pipeline.py --paths-to-mutate=apps/game/projector.py --paths-to-mutate=apps/game/rules.py --paths-to-mutate=apps/game/validator.py --paths-to-mutate=apps/game/environment.py --paths-to-mutate=apps/replay/engine.py
	mutmut results

explain:
	$(PYTHON) scripts/explain_hot_queries.py

backup:
	bash scripts/backup.sh

restore:
	bash scripts/restore.sh
