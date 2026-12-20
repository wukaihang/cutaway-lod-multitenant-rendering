.DEFAULT_GOAL := test
PYTHON ?= data/.venv/bin/python
CXX ?= g++
# Validate the identifier before it can become part of a recipe or a target.
ifneq ($(CUTAWAY_RUN),)
ifeq ($(shell printf '%s\n' '$(subst ','"'"',$(CUTAWAY_RUN))' | grep -Ex '[A-Za-z0-9][A-Za-z0-9_-]{0,62}'),)
$(error Invalid CUTAWAY_RUN)
endif
endif
RUN_ROOT := data/rental/$(CUTAWAY_RUN)
.PHONY: rental-probe rental-verify rental-check rental-name
rental-name:
	@test -n "$$CUTAWAY_RUN" || { echo "Set CUTAWAY_RUN to a new campaign name"; exit 2; }

e3-prepare e3-evaluate e3-figures e3-review-summary e3-native: rental-name
rental-check:
	$(PYTHON) -c 'from src.e3.device import verified; verified()'

e3-check e3-run e3-plates e3-review: rental-check
rental-probe:
	$(PYTHON) -m scripts.rental probe
rental-verify:
	$(PYTHON) -m scripts.rental verify
export OPENBLAS_NUM_THREADS := 1
export MPLBACKEND := Agg

.PHONY: test e3-native e3-prepare e3-check e3-run e3-evaluate e3-figures e3-review e3-review-summary e3-plates

test:
	$(PYTHON) -m unittest discover -s tests
ifneq ($(wildcard scripts/test*.py),)
	$(PYTHON) -m unittest discover -s scripts
endif

e3-native: $(RUN_ROOT)/packed/select.so $(RUN_ROOT)/packed/quality.so

$(RUN_ROOT)/packed/%.so: src/e3/%.cpp | rental-name
	mkdir -p $(@D)
	$(CXX) -std=c++17 -O3 -ffp-contract=off -fPIC -shared -Wall -Wextra $< -o $@.tmp
	mv $@.tmp $@

e3-prepare: e3-native
	$(PYTHON) -m src.e3.prepare
	$(PYTHON) -m src.e3.prw
	set -e; for method in qem fch b33; do \
		$(PYTHON) -m src.e3.build_lod $$method; \
		$(PYTHON) -m src.e3.probes $$method; \
	done
	$(PYTHON) -m src.e3.trajectories
	$(PYTHON) -m src.e3.expand
	$(PYTHON) -m src.e3.pack D1 D2 D3 full
	$(PYTHON) -m src.e3.synthetic

e3-check: e3-native test
	$(PYTHON) -m src.e3.pilot
	$(PYTHON) -m src.e3.pilot --calibrate
	$(PYTHON) -m src.e3.audit
	$(PYTHON) -m src.e3.validate

e3-run: e3-native
	$(PYTHON) -m src.e3.batch core budgets ablation D2 D3
	$(PYTHON) -m src.e3.batch full synthetic

e3-evaluate: e3-native
	set -e; for scene in D1 D2 D3 full step_1_0 step_1_5 step_1_20 step_4_0 step_4_5 step_4_20 step_8_0 step_8_5 step_8_20; do \
		$(PYTHON) -m src.e3.metrics $$scene; \
	done
	$(PYTHON) -m src.e3.statistics
	$(PYTHON) -m src.e3.ledger
	$(PYTHON) -m src.e3.diagnose

e3-review: e3-native
	$(PYTHON) -m src.e3.review_data
	$(PYTHON) -m src.e3.review collect
	$(PYTHON) -m src.e3.review evaluate
	$(MAKE) e3-review-summary

e3-review-summary:
	$(PYTHON) -m src.e3.spatial
	$(PYTHON) -m src.e3.review_detail

e3-plates:
	$(PYTHON) -m src.e3.relief

e3-figures:
	@test -f $(RUN_ROOT)/review/plates/views.json || $(MAKE) e3-plates
	$(PYTHON) -m src.e3.atlas
	$(PYTHON) -m src.e3.explorer
	$(PYTHON) -m src.e3.plots
	$(PYTHON) -m src.e3.decision_plot
