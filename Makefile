.PHONY: install test data build validate demo app

# DATA=sample (default): synthetic batches in warehouse/seeds, committed to Git.
# DATA=private: your real batches in warehouse/seeds_private (git-ignored),
#               built into a separate warehouse/brewday_private.duckdb.
DATA ?= sample

# How much guests' ratings count in a beer's score, 0-1 (rest is yours): make app GUEST_WEIGHT=0.5
ifdef GUEST_WEIGHT
export BREWDAY_GUEST_WEIGHT := $(GUEST_WEIGHT)
endif

# Use your local BJCP style data (warehouse/seeds_bjcp/, git-ignored) when it's there.
ifneq ($(wildcard warehouse/seeds_bjcp/style_guide_bjcp.csv),)
export BREWDAY_BJCP_SEEDS ?= seeds_bjcp
endif
ifeq ($(DATA),private)
export BREWDAY_SEEDS := seeds_private
export BREWDAY_DB := brewday_private.duckdb
CHECK_DATA = @test -d warehouse/seeds_private || (echo "warehouse/seeds_private/ not found"; exit 1)
endif

install:
	pip install -e ".[dev,warehouse,app]"

test:
	pytest -q

data:
	python scripts/generate_sample_data.py

build:
	$(CHECK_DATA)
	cd warehouse && dbt build --profiles-dir . --full-refresh   # seeds are tiny; full refresh picks up new seed columns

validate:
	$(CHECK_DATA)
	cd warehouse && dbt parse --profiles-dir . --quiet && mf validate-configs

demo:
	brewday plan recipes/citra_pale_ale.toml
	brewday keg --og 1.054 --fg 1.011 --cost 58
	brewday recommend

app:
	$(CHECK_DATA)
	streamlit run app/streamlit_app.py --server.address 0.0.0.0 --server.headless true   # open the Network URL on your phone
