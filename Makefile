.PHONY: up test eval demo
up:
	docker compose up --build
test:
	uv run pytest -q
eval:
	python3 -m evals.run_benchmark --stateless-eval
demo:
	docker compose exec api python -m evals.smoke
