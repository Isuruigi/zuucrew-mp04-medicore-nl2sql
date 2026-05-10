.PHONY: up down logs test shell db-shell install lint

## Start all services (PostgreSQL + Redis + App)
up:
	docker compose up -d

## Stop all services
down:
	docker compose down

## Stream app logs
logs:
	docker compose logs -f app

## Run the full test suite
test:
	docker compose exec app pytest tests/ -v

## Open a bash shell in the app container
shell:
	docker compose exec app bash

## Open a PostgreSQL shell
db-shell:
	docker compose exec postgres psql -U postgres -d medicore

## Install Python dependencies locally (for development)
install:
	pip install -r requirements.txt

## Run the Streamlit dashboard locally
dashboard:
	streamlit run dashboard/app.py

## Run the integration test suite locally
run-tests:
	python tests/test_queries.py

## Run the pre-built analytics dashboard locally
prebuilt:
	python dashboard/pre_built_dashboard.py
