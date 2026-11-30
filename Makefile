.PHONY: init-db migrate pipeline test-backend test-frontend build-frontend run-backend run-frontend

init-db:
	python -m alembic upgrade head
	python -m backend.app.db.init_db

migrate:
	python -m alembic upgrade head

pipeline:
	python scripts/run_pipeline.py

test-backend:
	python -m pytest -v backend/tests/

test-frontend:
	cd frontend && npm.cmd run test:run

build-frontend:
	cd frontend && npm.cmd run build

run-backend:
	python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

run-frontend:
	cd frontend && npm.cmd run dev
