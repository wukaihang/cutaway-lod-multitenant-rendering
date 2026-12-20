.DEFAULT_GOAL := help
export CUTAWAY_WORK ?= $(HOME)/cutaway-work
export OPENBLAS_NUM_THREADS := 1
export MPLBACKEND := Agg
PYTHON ?= $(CUTAWAY_WORK)/.venv/bin/python
CXX ?= g++
DEVICES ?= 0,1,2,3
export FROM
.PHONY: help test inputs inputs-all probe verify chapter3 chapter4 native gpu
.PHONY: e3-plan e3-prepare e3-check e3-core e3-core-evaluate e3-budgets e3-ablation
.PHONY: e3-external e3-scale-prepare e3-scale e3-synthetic e3-evaluate e3-review e3-figures e3-export
.PHONY: e4-import e4-plan e4-pilot

help:
	@echo 'Offline    make test | inputs | inputs-all | e3-plan | e4-plan'
	@echo 'Shared     make mac-check | e3-calibrate MODE=FLAT | python -m scripts.campaign --help'
	@echo 'Rental     make probe | verify  (set CUTAWAY_RUN first)'
	@echo 'Chapter 3  e3-prepare > e3-check > e3-core > e3-core-evaluate'
	@echo 'Extensions e3-budgets | e3-ablation | e3-external | e3-scale | e3-synthetic'
	@echo 'Analysis   e3-evaluate > e3-review > e3-figures'
	@echo 'Handoff    e3-scale-prepare > e3-export'
	@echo 'Chapter 4  new CUTAWAY_RUN > e4-import FROM=... > e4-pilot'

test:
	$(PYTHON) -m unittest discover -s tests
inputs:
	$(PYTHON) -m scripts.inputs
inputs-all:
	$(PYTHON) -m scripts.inputs --all
probe:
	$(PYTHON) -m scripts.rental probe --devices "$(DEVICES)"
verify:
	$(PYTHON) -m scripts.rental verify
chapter3:
	$(PYTHON) -c 'from src.e3.environment import bind; bind(3)'
chapter4:
	$(PYTHON) -c 'from src.e3.environment import bind; bind(4)'
gpu:
	$(PYTHON) -c 'from src.e3.device import verified; verified()'
native:
	$(PYTHON) -m scripts.native "$(CXX)"

e3-plan:
	$(PYTHON) -m src.e3.batch --plan core budgets ablation D2 D3 full synthetic

e3-prepare: chapter3 inputs native
	$(PYTHON) -m src.e3.prepare
	set -e; for method in qem fch b33; do \
		$(PYTHON) -m src.e3.build_lod $$method; \
		$(PYTHON) -m src.e3.probes $$method; \
	done
	$(PYTHON) -m src.e3.trajectories
	$(PYTHON) -m src.e3.pack D1

e3-check: chapter3 gpu native test
	$(PYTHON) -m src.e3.pilot
	$(PYTHON) -m src.e3.pilot --calibrate
	$(PYTHON) -m src.e3.audit
	$(PYTHON) -m src.e3.validate

e3-core e3-budgets e3-ablation: chapter3 gpu native
	$(PYTHON) -m src.e3.batch $(@:e3-%=%)

e3-core-evaluate: chapter3 native
	$(PYTHON) -m src.e3.metrics D1
	$(PYTHON) -m src.e3.ledger --core
	$(PYTHON) -m src.e3.statistics --core

e3-external: chapter3 gpu inputs-all native
	$(PYTHON) -m src.e3.prw
	$(PYTHON) -m src.e3.expand D2 D3
	$(PYTHON) -m src.e3.pack D2 D3
	$(PYTHON) -m src.e3.batch D2 D3

e3-scale-prepare: chapter3 inputs native
	$(PYTHON) -m src.e3.expand full
	$(PYTHON) -m src.e3.pack full
e3-scale: chapter3 gpu native
	$(PYTHON) -m src.e3.batch full
e3-synthetic: chapter3 gpu native
	$(PYTHON) -m src.e3.synthetic
	$(PYTHON) -m src.e3.batch synthetic

e3-evaluate: chapter3 native
	set -e; for scene in D1 D2 D3 full step_1_0 step_1_5 step_1_20 step_4_0 step_4_5 step_4_20 step_8_0 step_8_5 step_8_20; do \
		$(PYTHON) -m src.e3.metrics $$scene; \
	done
	$(PYTHON) -m src.e3.ledger
	$(PYTHON) -m src.e3.statistics
	$(PYTHON) -m src.e3.diagnose

e3-review: chapter3 gpu native
	$(PYTHON) -m src.e3.review_data
	$(PYTHON) -m src.e3.review collect
	$(PYTHON) -m src.e3.review evaluate
	$(PYTHON) -m src.e3.spatial
	$(PYTHON) -m src.e3.review_detail

e3-figures: chapter3 gpu native
	$(PYTHON) -m src.e3.relief
	$(PYTHON) -m src.e3.atlas
	$(PYTHON) -m src.e3.explorer
	$(PYTHON) -m src.e3.plots
	$(PYTHON) -m src.e3.decision_plot

e3-export: chapter3
	$(PYTHON) -m scripts.handoff export
e4-import: chapter4 native
	$(PYTHON) -m scripts.handoff import --from-run "$$FROM"
e4-plan:
	$(PYTHON) -m scripts.scale plan --devices "$(DEVICES)"
e4-pilot: chapter4 gpu native
	$(PYTHON) -m scripts.scale run --devices "$(DEVICES)"

.PHONY: mac-check e3-calibrate
MODE ?= FLAT
mac-check:
	$(PYTHON) -m scripts.mac_tasks --formal "$(CUTAWAY_WORK)/mac-quality/formal" --output "$(CUTAWAY_WORK)/mac-quality/output"

e3-calibrate: chapter3 native
	$(PYTHON) -m src.e4 calibrate --devices "$(DEVICES)" --scene six --mode "$(MODE)" --name "$(MODE)"

.PHONY: e3-joint
e3-joint: chapter3 gpu native
	$(PYTHON) -m src.e3.batch joint
