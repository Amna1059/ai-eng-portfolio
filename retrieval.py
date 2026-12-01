import re

from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

CANDIDATES = 20   # chunks each search brings back
_model = None     # reranking model, loaded only once


# 1. split text into words for BM25
def tokenize(text):
    words = re.findall(r"[a-z0-9_]+", text.lower())
    parts = [p for w in words if "_" in w for p in w.split("_") if p]
    return words + parts


# 2. search by words
def bm25_search(store, question, n):
    data = store.get()
    texts, metas = data["documents"], data["metadatas"]
    if not texts:
        return []
    scores = BM25Okapi([tokenize(t) for t in texts]).get_scores(tokenize(question))
    best = sorted(range(len(texts)), key=lambda i: scores[i], reverse=True)[:n]
    return [Document(page_content=texts[i], metadata=metas[i] or {})
            for i in best if scores[i] > 0]


# 3. combine the two lists
def merge(result_lists, c=60):
    scores, docs = {}, {}
    for results in result_lists:
        for rank, doc in enumerate(results, start=1):
            key = doc.page_content
            scores[key] = scores.get(key, 0) + 1 / (c + rank)
            docs[key] = doc
    return [docs[key] for key in sorted(scores, key=scores.get, reverse=True)]

def rerank(question,docs):
    global _model
    if not docs:
        return docs
    if _model is None:
        from sentence_transformers import CrossEncoder
        _model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2")
    scores = _model.predict([(question, d.page_content) for d in docs])
    order = sorted(range(len(docs)), key=lambda i: scores[i], reverse=True)
    return [docs[i] for i in order]

# 4. run the search
# 5. run the search
class Retriever:
    def __init__(self, store, k=6, hybrid=False, use_rerank=False):
        self.store = store
        self.k = k
        self.hybrid = hybrid
        self.use_rerank = use_rerank

    def invoke(self, question):
        n = CANDIDATES if (self.hybrid or self.use_rerank) else self.k
        docs = self.store.similarity_search(question, k=n)              # by meaning
        if self.hybrid:
            docs = merge([docs, bm25_search(self.store, question, n)])  # add words
        if self.use_rerank:
            docs = rerank(question, docs[:CANDIDATES])                  # reorder
        return docs[:self.k]                                            # best 6