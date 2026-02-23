from typing import List, Dict, Any, Optional

from azure.core.credentials import TokenCredential
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery


class SearchHelper:
    def __init__(
        self,
        endpoint: str,
        index_name: str,
        credential: TokenCredential,
        openai_client,
        embed_model: str,
        search_api_key: Optional[str] = None,
        retrieval_mode: str = "hybrid",
    ):
        # If an API key is provided, use it for Azure AI Search auth.
        # Otherwise, fall back to Entra ID (TokenCredential).
        if search_api_key:
            search_credential = AzureKeyCredential(search_api_key)
        else:
            search_credential = credential

        self.client = SearchClient(
            endpoint=endpoint,
            index_name=index_name,
            credential=search_credential,
        )

        self.openai_client = openai_client
        self.embed_model = embed_model
        self.retrieval_mode = (retrieval_mode or "hybrid").lower()

    def retrieve(self, user_query: str, k: int = 5) -> List[Dict[str, Any]]:
        # 1) Embed user query using same OpenAI client
        emb = self.openai_client.embeddings.create(
            model=self.embed_model,
            input=user_query,
        )
        query_vector = emb.data[0].embedding

        # 2) Vector search in Azure AI Search
        vector_query = VectorizedQuery(
            vector=query_vector,
            k_nearest_neighbors=k,
            fields="embedding",
        )

        search_text = user_query if self.retrieval_mode == "hybrid" else None

        results = self.client.search(
            search_text=search_text,
            vector_queries=[vector_query],
            select=["token", "source", "title"],  # token required; source/title optional
            top=k,
        )

        docs = []
        for r in results:
            docs.append(
                {
                    "token": r.get("token", ""),
                    "source": r.get("source", "unknown"),
                    "title": r.get("title", "untitled"),
                }
            )
        return docs

    @staticmethod
    def build_context(docs: List[Dict[str, Any]]) -> str:
        chunks = [d["token"] for d in docs if d.get("token")]
        return "\n------\n".join(chunks)

    @staticmethod
    def build_citations(docs: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        # deduplicate by (source,title)
        seen = set()
        out = []
        for d in docs:
            key = (d.get("source", "unknown"), d.get("title", "untitled"))
            if key not in seen:
                seen.add(key)
                out.append({"source": key[0], "title": key[1]})
        return out