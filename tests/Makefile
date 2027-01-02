# Run from the top folder. Once: make -C tests setup. Then: make -C tests check
PY ?= python3
TOP := $(abspath $(CURDIR)/..)
export PATH := $(TOP)/.venv/bin:$(PATH)

.PHONY: setup check-quick check check-full browser ratchet
setup:
	cd $(TOP) && $(PY) -m venv --system-site-packages .venv
	cd $(TOP) && .venv/bin/pip install -q ruff==0.14.10 mypy==2.3.1 bandit==1.9.2 radon==6.0.1

check-quick:            # seconds
	cd $(TOP) && ruff check -q --config tests/ruff.toml sdr-scan tests
	cd $(TOP) && $(PY) tests/check_quality.py
	cd $(TOP) && shellcheck install.sh

check: check-quick      # about a minute
	cd $(TOP) && bandit -q -r sdr-scan -ll
	cd $(TOP) && $(PY) tests/check_secrets.py
	cd $(TOP) && PYTHONPATH=tests $(PY) -m unittest -q tests/test_existing.py tests/test_features.py tests/test_scan_order.py tests/test_review.py tests/test_tools.py tests/test_scan_tools.py tests/test_tool_pages.py tests/test_results.py tests/test_analysis.py tests/test_known.py tests/test_guide.py tests/test_satellites.py tests/test_cubesats.py tests/test_masts.py tests/test_radar.py tests/test_safety.py tests/test_sigfox.py tests/test_installer.py tests/test_updates.py tests/test_shortwave.py tests/test_scanner.py tests/test_outputs.py tests/test_channels.py tests/test_colours.py tests/test_orbcomm.py tests/test_satmessages.py tests/requirements/test_never.py

browser:                # needs Node.js and Playwright
	cd $(TOP) && node tests/browser.js

check-full: check browser

ratchet:                # after an improvement
	cd $(TOP) && $(PY) tests/check_quality.py --save
