import os
from pathlib import Path

from dotenv import load_dotenv

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

from openai import AzureOpenAI

from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential

# FORCE load .env from project root
BASE_DIR = Path(__file__).resolve().parents[3]
ENV_PATH = BASE_DIR / ".env"

print("Loading .env from:", ENV_PATH)

load_dotenv(dotenv_path=ENV_PATH, override=True)


def get_openai_client():
    """
    Same idea as main.py:
    - Prefer API key + endpoint when present
    - Otherwise use Foundry project auth (requires `az login`)
    """
    api_version = os.getenv("OPENAI_API_VERSION") or "2024-10-21"

    openai_api_key = os.getenv("AZURE_OPENAI_API_KEY")
    openai_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")

    if openai_api_key and openai_endpoint:
        return AzureOpenAI(
            api_key=openai_api_key,
            azure_endpoint=openai_endpoint,
            api_version=api_version,
        )

    # Foundry Project fallback
    project_endpoint = os.getenv("PROJECT_ENDPOINT")
    if not project_endpoint:
        raise RuntimeError(
            "Missing PROJECT_ENDPOINT. Set it in .env (Foundry project endpoint)."
        )

    credential = DefaultAzureCredential()
    project_client = AIProjectClient(endpoint=project_endpoint, credential=credential)

    # Returns an OpenAI-compatible client scoped to the Foundry project
    return project_client.get_openai_client(api_version=api_version)


def main():
    load_dotenv()

    # Azure AI Search settings (you already have these)
    search_endpoint = os.getenv("AZURE_AI_SEARCH_ENDPOINT")
    index_name = os.getenv("AZURE_AI_SEARCH_INDEX_NAME")
    search_api_key = os.getenv("AZURE_AI_SEARCH_API_KEY")

    if not (search_endpoint and index_name and search_api_key):
        raise RuntimeError(
            "Missing Azure AI Search settings. "
            "Need AZURE_AI_SEARCH_ENDPOINT, AZURE_AI_SEARCH_INDEX_NAME, AZURE_AI_SEARCH_API_KEY."
        )

    # Embedding deployment name in your Foundry project (or Azure OpenAI)
    embed_model = os.getenv("AZURE_AI_EMBED_DEPLOYMENT_NAME")
    if not embed_model:
        raise RuntimeError("Missing AZURE_AI_EMBED_DEPLOYMENT_NAME in .env")

    openai_client = get_openai_client()

    search_client = SearchClient(
        endpoint=search_endpoint,
        index_name=index_name,
        credential=AzureKeyCredential(search_api_key),
    )

    # Read sample data
    with open("sample_data.txt", "r", encoding="utf-8") as f:
        lines = [ln.strip() for ln in f.readlines() if ln.strip()]

    # Create docs with embeddings
    docs = []
    for i, chunk in enumerate(lines):
        print(f"Embedding chunk {i}...")

        emb = openai_client.embeddings.create(
            model=embed_model,
            input=chunk,
        )
        vector = emb.data[0].embedding

        docs.append(
            {
                "id": f"doc-{i}",
                "token": chunk,
                "embedding": vector,
                "source": "sample_data.txt",
                "title": "Company Info",
            }
        )

    print("Uploading documents to Azure AI Search...")
    result = search_client.upload_documents(documents=docs)
    print("Upload result:", result)
    print("DONE ✅")


if __name__ == "__main__":
    main()