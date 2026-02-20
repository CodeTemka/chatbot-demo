import contextlib
import os

import fastapi
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from openai import AzureOpenAI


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
    # This avoids common 403s in local environments where the signed-in identity
    # can access the Foundry project but doesn't have direct model inference rights.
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

    search_helper = None
    if search_endpoint and search_index and embed_model:
        search_helper = SearchHelper(
            endpoint=search_endpoint,
            index_name=search_index,
            credential=credential,
            openai_client=openai_client,
            embed_model=embed_model,
        )

    app.state.search_helper = search_helper

    app.state.project_client = project_client
    app.state.openai_client = openai_client
    app.state.chat_model = model

    try:
        yield
    finally:
        # Close the project client (openai_client doesn't require close in most cases)
        project_client.close()


def create_app():
    # Load .env for local development
    if not os.getenv("RUNNING_IN_PRODUCTION"):
        load_dotenv(override=True)

    app = fastapi.FastAPI(lifespan=lifespan)

    # Optional: if you serve any static assets
    app.mount("/static", StaticFiles(directory="api/static"), name="static")

    from . import routes
    app.include_router(routes.router)

    return app
