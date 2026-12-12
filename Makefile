.PHONY: install test data build validate demo

install:
	pip install -e ".[dev,warehouse]"

test:
	pytest -q

data:
	python scripts/generate_sample_data.py

build:
	cd warehouse && dbt build --profiles-dir .

validate:
	cd warehouse && mf validate-configs

demo:
	brewday plan recipes/citra_pale_ale.toml
	brewday keg --og 1.054 --fg 1.011 --cost 58
	brewday recommend
