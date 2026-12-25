.PHONY: build test test-python-min test-python-newest fmt check install-hooks sync

UV ?= uv
HOOK_SRC := bin/git-hooks/pre-commit
SOURCES := src tests redland-forge.py

# The suite runs at both ends of the Python range. PYTHON_MIN matches the
# requires-python floor. PYTHON_TESTED_NEWEST is the newest stable Python
# tested, not a support limit; raise it by hand when a new release is
# available. uv downloads either one if it is missing. The newest run uses
# .venv, so later plain uv run commands get the newest too; the minimum run
# gets its own uv environment so switching versions does not rebuild .venv.
PYTHON_MIN := 3.11
PYTHON_TESTED_NEWEST := 3.14
MIN_VENV := $(CURDIR)/.venv-py$(PYTHON_MIN)

# uv commands without --python use PYTHON_TESTED_NEWEST too, so check, fmt,
# sync and test-python-newest agree on .venv rather than rebuilding it for
# whichever ran last. A target passing --python still wins.
export UV_PYTHON := $(PYTHON_TESTED_NEWEST)

# Each environment is synced once, before the targets that use it, so
# parallel make never has two uv commands building one environment. uv
# removes .venv, stamp included, when it rebuilds it on another Python, and
# the stamp names the version, so either change syncs it again.
VENV_STAMP := .venv/.synced-py$(PYTHON_TESTED_NEWEST)
MIN_VENV_STAMP := $(MIN_VENV)/pyvenv.cfg

# pytest-xdist workers for make test: one worker per performance core where
# the shell exports PERF_CORES, else one worker per CPU. Small suites can
# override this with PYTEST_WORKERS=0 to avoid worker start-up cost.
# Override for one run with make test PYTEST_WORKERS=6.
PYTEST_WORKERS ?= $(or $(PERF_CORES),auto)

build:
	$(UV) build

test: test-python-min test-python-newest

test-python-min: $(MIN_VENV_STAMP)
	UV_PROJECT_ENVIRONMENT=$(MIN_VENV) \
		$(UV) run --python $(PYTHON_MIN) pytest -n $(PYTEST_WORKERS) -q

test-python-newest: $(VENV_STAMP)
	$(UV) run --python $(PYTHON_TESTED_NEWEST) pytest -n $(PYTEST_WORKERS) -q

$(VENV_STAMP): pyproject.toml $(wildcard uv.lock)
	$(UV) sync
	touch $@

$(MIN_VENV_STAMP): pyproject.toml $(wildcard uv.lock)
	UV_PROJECT_ENVIRONMENT=$(MIN_VENV) $(UV) sync --python $(PYTHON_MIN)
	touch $@

fmt: $(VENV_STAMP)
	$(UV) run ruff check --select I --fix $(SOURCES)
	$(UV) run black $(SOURCES)

check: $(VENV_STAMP)
	$(UV) run ruff check $(SOURCES)
	$(UV) run black --check $(SOURCES)
	$(UV) run mypy $(SOURCES)

# Install the committed hook as the git pre-commit hook (not committed).
# When core.hooksPath is set git runs hooks from there instead, possibly a
# directory shared by every repository, so refuse rather than write into it.
install-hooks: $(HOOK_SRC)
	@set -e; \
	if hooks_path="$$(git config --get core.hooksPath)"; then \
		echo "core.hooksPath is set to $$hooks_path, so git would not run a hook installed here; unset it and rerun." >&2; \
		exit 1; \
	fi; \
	hooks_dir="$$(git rev-parse --git-common-dir)/hooks"; \
	mkdir -p "$$hooks_dir"; \
	install -m 0755 "$(HOOK_SRC)" "$$hooks_dir/pre-commit"; \
	echo "Installed $$hooks_dir/pre-commit"

sync:
	$(UV) sync
