# Chatbot Demo (Azure AI Foundry + Azure OpenAI)

Minimal full-stack chatbot template with:
- FastAPI backend (`src/api`)
- React + Vite frontend (`src/frontend`)
- Optional Azure AI Search RAG retrieval
- SQLite-backed conversation and trace history

## Prerequisites
- Python 3.10+
- Node.js 18+
- Azure resources configured in `.env`

## Environment setup
Create `src/.env` (or `src/api/.env`) with at least:

```env
PROJECT_ENDPOINT=<your_foundry_project_endpoint>
AZURE_AI_CHAT_DEPLOYMENT_NAME=<your_chat_deployment_name>
OPENAI_API_VERSION=2024-10-21
```

Optional (recommended for retrieval):

```env
AZURE_AI_SEARCH_ENDPOINT=<your_search_endpoint>
AZURE_AI_SEARCH_INDEX_NAME=<your_search_index>
AZURE_AI_EMBED_DEPLOYMENT_NAME=<your_embedding_deployment>
AZURE_AI_SEARCH_API_KEY=<your_search_api_key>
```

Optional (use Azure OpenAI API key mode instead of project auth):

```env
AZURE_OPENAI_API_KEY=<your_openai_api_key>
AZURE_OPENAI_ENDPOINT=<your_openai_endpoint>
```

## Validate environment first (new)

```bash
cd src
python -m api.validate_env
```

This prints missing required/recommended variables and warns about partial RAG or OpenAI API-key configuration.

## Run locally

Backend:

```bash
cd src
python -m pip install -r requirements.txt
uvicorn api.main:create_app --factory --reload --host 0.0.0.0 --port 8000
```

Frontend:

```bash
cd src/frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Optional data tasks
- Ingest sample data into Azure AI Search:

```bash
cd src/api/data
python ingest_data.py
```

- Dry-run evaluation dataset validation:

```bash
cd src/api/data
python evaluate_rag.py --dry-run
```
