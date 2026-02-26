import contextlib
import os
from pathlib import Path

import fastapi
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from openai import AzureOpenAI

from .db import init_db


@contextlib.asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    """
    Startup/shutdown hook.
    Creates a Foundry AIProjectClient, then gets an authenticated AzureOpenAI client from it.
    Stores both on app.state so routes can use them.
    """
    project_endpoint = os.environ["PROJECT_ENDPOINT"]
    model = os.environ["AZURE_AI_CHAT_DEPLOYMENT_NAME"]

    # Foundry docs: Entra ID auth via TokenCredential (DefaultAzureCredential is common)
    # Ensure you ran: az login
    credential = DefaultAzureCredential()

    project_client = AIProjectClient(
        endpoint=project_endpoint,
        credential=credential,
    )

    # Prefer API key auth for chat when provided.
    openai_api_key = os.getenv("AZURE_OPENAI_API_KEY")
    openai_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    api_version = os.getenv("OPENAI_API_VERSION")

    if openai_api_key and openai_endpoint:
        openai_client = AzureOpenAI(
            api_key=openai_api_key,
            azure_endpoint=openai_endpoint,
            api_version=api_version,
        )
    else:
        # Fallback to Foundry-project authenticated client.
        openai_client = project_client.get_openai_client(api_version=api_version)

    from .search_helper import SearchHelper

    search_endpoint = os.getenv("AZURE_AI_SEARCH_ENDPOINT")
    search_index = os.getenv("AZURE_AI_SEARCH_INDEX_NAME")
    embed_model = os.getenv("AZURE_AI_EMBED_DEPLOYMENT_NAME")

    # NEW: API key for Azure AI Search
    search_api_key = os.getenv("AZURE_AI_SEARCH_API_KEY")
    retrieval_mode = os.getenv("RETRIEVAL_MODE", "hybrid").lower()
    retrieval_top_k = int(os.getenv("RETRIEVAL_TOP_K", "5"))

    search_helper = None
    if search_endpoint and search_index and embed_model:
        search_helper = SearchHelper(
            endpoint=search_endpoint,
            index_name=search_index,
            credential=credential,          # still used for other things if needed
            search_api_key=search_api_key,  # NEW: enables AzureKeyCredential path
            openai_client=openai_client,
            embed_model=embed_model,
            retrieval_mode=retrieval_mode,
        )

    app.state.search_helper = search_helper
    BASE_DIR = Path(__file__).resolve().parent
    default_db_path = BASE_DIR / "data" / "chatbot.db"

    db_path = Path(os.getenv("CHATBOT_DB_PATH", default_db_path))
    app.state.db = init_db(db_path)
    app.state.project_client = project_client
    app.state.openai_client = openai_client
    app.state.chat_model = model
    app.state.retrieval_mode = retrieval_mode
    app.state.retrieval_top_k = retrieval_top_k

    try:
        yield
    finally:
        project_client.close()
        app.state.db.close()


def create_app():
    api_dir = Path(__file__).resolve().parent
    src_dir = api_dir.parent

    # Load .env for local development
    if not os.getenv("RUNNING_IN_PRODUCTION"):
        src_env_path = api_dir.parent / ".env"
        api_env_path = api_dir / ".env"

        # Load shared app settings first, then api/.env to override auth/runtime values.
        if src_env_path.exists():
            load_dotenv(dotenv_path=src_env_path, override=True)
        if api_env_path.exists():
            load_dotenv(dotenv_path=api_env_path, override=True)
        if not src_env_path.exists() and not api_env_path.exists():
            load_dotenv(override=True)

    app = fastapi.FastAPI(lifespan=lifespan)

    backend_static_dir = api_dir / "static"
    app.mount("/static", StaticFiles(directory=str(backend_static_dir)), name="static")

    frontend_dist_dir = src_dir / "frontend" / "dist"
    frontend_assets_dir = frontend_dist_dir / "assets"
    frontend_index_path = frontend_dist_dir / "index.html"
    serve_frontend_dist = os.getenv("SERVE_FRONTEND_DIST", "false").lower() == "true"
    frontend_dist_ready = serve_frontend_dist and frontend_assets_dir.exists() and frontend_index_path.exists()

    app.state.serve_frontend_dist = frontend_dist_ready
    app.state.frontend_index_path = frontend_index_path

    if frontend_dist_ready:
        app.mount("/assets", StaticFiles(directory=str(frontend_assets_dir)), name="frontend-assets")

    from . import routes
    app.include_router(routes.router)

    return app


# Gunicorn entrypoint (for Docker/prod): `api.main:app`
app = create_app()
