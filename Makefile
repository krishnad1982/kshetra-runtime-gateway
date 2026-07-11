.DEFAULT_GOAL := help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

dev: ## Start full local stack (postgres + redis + fastapi + react)
	docker compose up -d

sidecar: ## Start dev stack + collector sidecar
	docker compose --profile sidecar up -d

down: ## Stop all services
	docker compose --profile sidecar down

seed: ## Seed demo events into a running stack
	docker compose exec fastapi python /app/seed_events.py

logs: ## Tail all service logs
	docker compose logs -f --tail=100

build: ## Rebuild all images
	docker compose build --pull

.PHONY: help dev sidecar down seed logs build
