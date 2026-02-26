# Chatbot Demo (Azure AI Foundry + Azure OpenAI)

Minimal full-stack chatbot template with:
- FastAPI backend (`src/api`)
- React + Vite frontend (`src/frontend`)
- Optional Azure AI Search RAG retrieval
- SQLite-backed conversation and trace history

## Prerequisites
- Python 3.10+
- Node.js 18+
- Azure CLI (`az`) and Azure Developer CLI (`azd`)
- Azure resources configured in `.env`

## Environment setup
Copy the example files first:

```powershell
Copy-Item src/.env.example src/.env
Copy-Item src/api/.env.example src/api/.env
Copy-Item src/frontend/.env.local.example src/frontend/.env.local
```

Then fill in values as needed:

| Variable(s) | File | Required | When needed | Notes |
|---|---|---|---|---|
| `PROJECT_ENDPOINT` | `src/.env` | Yes | Always | Foundry project endpoint |
| `AZURE_AI_CHAT_DEPLOYMENT_NAME` | `src/.env` | Yes | Always | Chat model deployment name |
| `OPENAI_API_VERSION` | `src/.env` | Recommended | Always | Defaults can change; pin explicitly |
| `CHATBOT_DB_PATH` | `src/.env` | Optional | Custom DB path | Defaults to `api/data/chatbot.db` |
| `AZURE_AI_SEARCH_ENDPOINT`, `AZURE_AI_SEARCH_INDEX_NAME`, `AZURE_AI_EMBED_DEPLOYMENT_NAME` | `src/.env` | Optional | Enable RAG retrieval | Set all 3 or none |
| `AZURE_AI_SEARCH_API_KEY` | `src/.env` | Optional | Search API-key auth | Needed when using AzureKeyCredential |
| `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT` | `src/.env` | Optional | Use OpenAI API-key mode | Set both or remove both |
| `AUTH_REQUIRED`, `AUTH_MODE` | `src/api/.env` | Optional | Control auth behavior | Defaults: `false`, `dev` |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | `src/api/.env` | Conditional | Entra bearer-token validation | Required for `AUTH_MODE=entra` |
| `SERVE_FRONTEND_DIST` | `src/api/.env` | Optional | Serve built React app from FastAPI `/` | Set `true` for single-service deployment |
| `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_TENANT_ID`, `VITE_ENTRA_SCOPE` | `src/frontend/.env.local` | Optional | Entra sign-in from React UI | Frontend only |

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

Quick backend-only smoke test:
- Open http://localhost:8000
- Use the **Chatbot Backend Playground** page to send a message over streaming SSE (`POST /chat`) without starting the React app.

Frontend:

```bash
cd src/frontend
npm install
npm run dev
```

Open http://localhost:5173 for the full React UI.

## Production-style local run (single service)

Build the frontend once, then serve API + frontend from FastAPI:

```powershell
cd src/frontend
npm ci
npm run build

cd ..
python -m pip install -r requirements.txt
$env:SERVE_FRONTEND_DIST="true"
uvicorn api.main:create_app --factory --host 0.0.0.0 --port 8000
```

- Open http://localhost:8000 for the React chat app.
- Backend playground remains available at http://localhost:8000/playground.
- For Linux containers/hosts, use `gunicorn` (already in `requirements.txt`) for multi-worker serving.

## Docker (single container)

```bash
docker build -t chatbot-demo:local .
docker run --rm -p 8000:8000 --env-file src/.env --env-file src/api/.env chatbot-demo:local
```

## Deploy to Azure (public internet via Container Apps)

This repo now includes:
- `azure.yaml` (azd project)
- `infra/main.bicep` (ACR + Container Apps env + public Container App)
- `infra/main.parameters.json` (env-driven parameter mapping)

Run from repo root:

```powershell
az login
azd auth login
azd env new chatbot-demo-dev
azd env set AZURE_LOCATION eastus2

# Optional: sync shared values from src/.env into the active azd environment.
# Dry run first:
.\scripts\sync-env-to-azd.ps1 -EnvFile src/.env -DryRun
# Apply:
.\scripts\sync-env-to-azd.ps1 -EnvFile src/.env

# Required app settings
azd env set PROJECT_ENDPOINT "https://<your-foundry-resource>.services.ai.azure.com/api/projects/<your-project>"
azd env set AZURE_AI_CHAT_DEPLOYMENT_NAME "<your-chat-deployment>"
azd env set OPENAI_API_VERSION "2024-10-21"

# RBAC scope inputs for managed identity (recommended)
# Resource IDs are used by infra/main.bicep to grant roles automatically.
azd env set AZURE_EXISTING_AIPROJECT_RESOURCE_ID "/subscriptions/<sub-id>/resourceGroups/<ai-project-rg>/providers/<provider>/<type>/<name>"
azd env set AZURE_OPENAI_RESOURCE_ID "/subscriptions/<sub-id>/resourceGroups/<rg>/providers/Microsoft.CognitiveServices/accounts/<openai-account>"

# Optional RAG settings
# azd env set AZURE_AI_SEARCH_ENDPOINT "https://<your-search>.search.windows.net"
# azd env set AZURE_AI_SEARCH_INDEX_NAME "<your-index>"
# azd env set AZURE_AI_EMBED_DEPLOYMENT_NAME "<your-embedding-deployment>"
# azd env set AZURE_AI_SEARCH_RESOURCE_ID "/subscriptions/<sub-id>/resourceGroups/<rg>/providers/Microsoft.Search/searchServices/<search-service>"
# azd env set AZURE_AI_SEARCH_API_KEY "<your-search-api-key>" # only if you intentionally use API key mode

azd up
```

Script notes:
- Default mode syncs a curated allow-list of deployment-relevant keys.
- Use `-AllKeys` to sync every non-empty key found in the dotenv file.

After deploy:
- Get public URL from `SERVICE_API_URI` in azd output/env.
- Verify:
  - `https://<your-url>/`
  - `https://<your-url>/health`
  - `https://<your-url>/ready`
  - Ask a chat question and confirm responses work with `AZURE_OPENAI_API_KEY` unset.

Non-code deployment checklist:
- Prefer managed identity in production: do not set `AZURE_OPENAI_API_KEY` unless needed for fallback.
- Ensure `AZURE_EXISTING_AIPROJECT_RESOURCE_ID` points to a resource in the AI project resource group.
- Ensure `AZURE_OPENAI_RESOURCE_ID` points to your Azure OpenAI account resource.
- Automatic RBAC assignment in this template applies when those resource IDs are in the same subscription/resource group targeted by the azd environment.
- Keep secrets out of repo files; use azd environment values and secret references only when required.
- Confirm `OPENAI_API_VERSION` and deployment names match your Azure resources.

## Run tests

```bash
cd src
python -m unittest discover -s api/tests
```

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
