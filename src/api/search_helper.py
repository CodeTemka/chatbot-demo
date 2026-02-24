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

    def retrieve(self, user_query: str, k: int = 5, retrieval_mode: Optional[str] = None) -> List[Dict[str, Any]]:
        emb = self.openai_client.embeddings.create(
            model=self.embed_model,
            input=user_query,
        )
        query_vector = emb.data[0].embedding

        vector_query = VectorizedQuery(
            vector=query_vector,
            k_nearest_neighbors=k,
            fields="embedding",
        )

        effective_mode = (retrieval_mode or self.retrieval_mode or "hybrid").lower()
        search_text = user_query if effective_mode == "hybrid" else None

        results = self.client.search(
            search_text=search_text,
            vector_queries=[vector_query],
            select=["token", "source", "title"],
            top=k,
        )

        docs = []
        for r in results:
            docs.append(
                {
                    "token": r.get("token", ""),
                    "source": r.get("source", "unknown"),
                    "title": r.get("title", "untitled"),
                    "score": r.get("@search.score", None),
                }
            )
        return docs

    @staticmethod
    def build_context(docs: List[Dict[str, Any]]) -> str:
        chunks = [d["token"] for d in docs if d.get("token")]
        return "\n------\n".join(chunks)

    @staticmethod
    def build_citations(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen = set()
        out = []
        for d in docs:
            key = (d.get("source", "unknown"), d.get("title", "untitled"))
            if key not in seen:
                seen.add(key)
                snippet = str(d.get("token", "")).strip().replace("\n", " ")
                if len(snippet) > 220:
                    snippet = f"{snippet[:217]}..."

                out.append(
                    {
                        "source": key[0],
                        "title": key[1],
                        "snippet": snippet,
                        "score": d.get("score"),
                    }
                )
        return out
