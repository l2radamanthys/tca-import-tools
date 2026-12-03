HOST ?= 127.0.0.1
PORT ?= 5001

.PHONY: help install run test

help: ## Muestra los comandos disponibles
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Instala las dependencias del proyecto con uv
	uv sync

run: ## Inicia la aplicación web local (http://$(HOST):$(PORT))
	uv run uvicorn app.main:app --reload --host $(HOST) --port $(PORT)

test: ## Ejecuta las pruebas unitarias con pytest
	uv run pytest -v
