"""Optional ChromaDB layer. If chromadb is missing, semantic search is simply unavailable."""
from .paths import vector_dir


class ChromaVectors:
    def __init__(self, path=None):
        import chromadb
        self.client = chromadb.PersistentClient(path=str(path or vector_dir()))
        self.col = self.client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})

    def upsert(self, ids, vectors, metas):
        self.col.upsert(ids=[str(i) for i in ids], embeddings=vectors, metadatas=metas)

    def delete_file(self, file_id):
        self.col.delete(where={"file_id": file_id})

    def delete_ids(self, ids):
        if ids:
            self.col.delete(ids=[str(i) for i in ids])

    def query(self, vector, n=10, file_ids=None):
        where = {"file_id": {"$in": list(file_ids)}} if file_ids else None
        res = self.col.query(query_embeddings=[vector], n_results=n, where=where)
        ids = res["ids"][0] if res.get("ids") else []
        dists = res["distances"][0] if res.get("distances") else []
        return [(int(i), float(d)) for i, d in zip(ids, dists)]

    def reset(self):
        self.client.delete_collection("chunks")
        self.col = self.client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})


def try_open():
    try:
        return ChromaVectors(), None
    except Exception as e:  # missing package or corrupt store: degrade, never crash
        return None, f"{type(e).__name__}: {e}"
