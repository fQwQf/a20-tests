# Common execution metadata gate; no board-specific assumptions.
.PHONY: check-execution
check-execution:
	$(PYTHON) tests/tools/native/check-execution.py

.PHONY: check-flat-user
check-flat-user:
	$(PYTHON) tests/tools/native/check-flat-user.py
