import logging
import time
from typing import Any, Dict, List, Optional
from uuid import uuid4

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config.env import settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Manages ChromaDB vector storage and Jina embeddings for role-scoped RAG."""

    def __init__(self) -> None:
        self.embedding_model = OpenAIEmbeddings(
            model="jina-embeddings-v3",
            api_key=settings.JINA_API_KEY,
            base_url="https://api.jina.ai/v1",
            check_embedding_ctx_length=False,
        )
        self.vector_store = Chroma(
            collection_name="documents",
            embedding_function=self.embedding_model,
            persist_directory=str(settings.CHROMA_DIR),
        )

    def embed_documents(self, text: str, meta_data: Dict[str, Any]) -> Dict[str, Any]:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", ".", " "],
        )
        texts = splitter.split_text(text)
        documents = []
        ids = []
        for index, chunk in enumerate(texts):
            documents.append(
                Document(
                    page_content=chunk,
                    metadata={"id": index, **meta_data},
                )
            )
            ids.append(str(uuid4()))

        batch_size = 5
        for i in range(0, len(documents), batch_size):
            batch_docs = documents[i : i + batch_size]
            batch_ids = ids[i : i + batch_size]
            self.vector_store.add_documents(documents=batch_docs, ids=batch_ids)
            if i + batch_size < len(documents):
                time.sleep(1.5)

        return {"total_chunks": len(documents), "ids": ids}

    def retrieve_documents(
        self, query: str, top_k: int = 5, role: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        try:
            search_kwargs: Dict[str, Any] = {
                "k": top_k,
                "fetch_k": 20,
                "lambda_mult": 0.5,
            }
            if role:
                search_kwargs["filter"] = {"role": role}

            retriever = self.vector_store.as_retriever(
                search_type="mmr",
                search_kwargs=search_kwargs,
            )
            results = retriever.invoke(query)
            return [{"text": doc.page_content, "metadata": doc.metadata} for doc in results]
        except Exception as exc:
            logger.exception("Error retrieving RAG documents: %s", exc)
            return []


embedding_service = EmbeddingService()


def ingest_documents_from_disk() -> None:
    """Embed any unindexed .txt knowledge base documents under backend/documents/."""
    documents_root = settings.DOCUMENTS_DIR
    role_folders = {
        "customer": documents_root / "customer",
        "waiter": documents_root / "waiter",
    }

    for role, folder_path in role_folders.items():
        if not folder_path.exists():
            logger.warning("Document folder not found: %s", folder_path)
            continue

        for file_path in folder_path.glob("*.txt"):
            document_id = file_path.stem
            existing = embedding_service.vector_store.get(
                where={"document_id": document_id},
                include=["metadatas"],
                limit=1,
            )
            if existing.get("ids"):
                logger.info("Already embedded, skipping: %s", file_path.name)
                continue

            text = file_path.read_text(encoding="utf-8")
            if not text.strip():
                continue

            logger.info("Embedding document '%s' for role '%s'...", file_path.name, role)
            embedding_service.embed_documents(
                text,
                {
                    "name": file_path.name,
                    "source": str(file_path.relative_to(documents_root)),
                    "document_id": document_id,
                    "role": role,
                },
            )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ingest_documents_from_disk()
