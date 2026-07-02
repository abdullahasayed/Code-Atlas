.PHONY: run dev-frontend build-frontend smoke seed

# One command → running app with the sample repo loaded.
run:
	./run.sh

# Rebuild the frontend (requires Node 18+).
build-frontend:
	cd frontend && npm install && npm run build

# Frontend dev server with hot reload (proxies /api to :4870).
dev-frontend:
	cd frontend && npm install && npm run dev

# API smoke test against the bundled sample.
smoke:
	python3 scripts/api_smoke.py orbit-sample

# Re-seed the curated explanation cache for the sample repo.
seed:
	python3 scripts/seed_sample_cache.py
