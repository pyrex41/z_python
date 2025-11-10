# Zapier Triggers API

RESTful Triggers API for webhook ingestion, durable storage, and reliable delivery to Zapier workflows.

## Overview

A simple, reliable webhook ingestion system modeled after proven patterns (Stripe Webhooks). Three core endpoints, one worker, standard CRUD operations for event-driven automation.

## Tech Stack

- **API Framework:** FastAPI (async)
- **Database:** PostgreSQL 16 with SQLModel/Alembic
- **Queue/Cache:** Redis 7 (Streams)
- **Package Manager:** UV (fast Python package management)
- **Testing:** pytest, ruff, mypy

## Quick Start

### Prerequisites

- Python 3.12+
- UV ([installation guide](https://github.com/astral-sh/uv))
- PostgreSQL 16
- Redis 7

### Installation

```bash
# Clone and navigate to project
cd zapier_python

# Install dependencies with UV
uv sync --all-extras

# Run tests
uv run pytest

# Start development server
uv run uvicorn src.main:app --reload
```

## Development

### Commands

```bash
# Install dependencies
uv sync

# Run linting
uv run ruff check .

# Run type checking
uv run mypy .

# Run tests with coverage
uv run pytest --cov

# Format code
uv run ruff format .
```

## API Endpoints

- `POST /events` - Ingest JSON events
- `GET /inbox` - Retrieve undelivered events
- `POST /ack` - Acknowledge delivered events

## Documentation

Full API documentation available at `/docs` when running the server.

## License

MIT
