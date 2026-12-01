import glob
import json
import statistics
import time

from langchain_community.vectorstores import Chroma
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag_engine import load_document
from retrieval import Retriever


# where is the correct chunk? (0 = not found)
def find_rank(docs, phrase):
    position = 1
    for doc in docs:
        text = doc.page_content.lower().replace("\n", " ")
        if phrase.lower() in text:
            return position
        position = position + 1
    return 0


# turn all positions into 3 results
def score(ranks):
    found = 0
    first = 0
    points = 0
    for rank in ranks:
        if rank > 0:
            found = found + 1
            points = points + 1 / rank
        if rank == 1:
            first = first + 1
    total = len(ranks)
    return found / total, first / total, points / total


# split the test pages into chunks and embed them
def build_store():
    documents = []
    for path in glob.glob("portfolio_docs/*.md"):
        documents = documents + load_document(path)

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunks = splitter.split_documents(documents)
    print("Chunks:", len(chunks))

    embeddings = GoogleGenerativeAIEmbeddings(model="gemini-embedding-2-preview")
    return Chroma.from_documents(documents=chunks, embedding=embeddings,
                                 collection_name="portfolio_eval")


# ask all 20 questions with one search setup
def run_setup(store, questions, hybrid, use_rerank):
    retriever = Retriever(store, k=6, hybrid=hybrid, use_rerank=use_rerank)
    retriever.invoke("warm up")   # first run is slow, so don't time it

    ranks = []
    times = []
    for item in questions:
        start = time.perf_counter()
        docs = retriever.invoke(item["question"])
        times.append(time.perf_counter() - start)
        ranks.append(find_rank(docs, item["phrase"]))
    return ranks, times


# run all four searches and print the table
def main():
    store = build_store()
    with open("eval_questions.json", encoding="utf-8") as f:
        questions = json.load(f)

    # name, hybrid, use_rerank
    setups = [("baseline", False, False),
              ("hybrid", True, False),
              ("rerank", False, True),
              ("both", True, True)]

    rows = []
    for name, hybrid, use_rerank in setups:
        print("Running", name, "(waiting 60s first, to avoid a rate limit)")
        time.sleep(60)
        ranks, times = run_setup(store, questions, hybrid, use_rerank)
        print("  positions:", ranks)
        rows.append((name, score(ranks), statistics.median(times)))

    print()
    print("setup      hit@6  top1   mrr@6  median_sec")
    for name, (hit, top1, mrr), seconds in rows:
        print(f"{name:<10} {hit:<6.2f} {top1:<6.2f} {mrr:<6.2f} {seconds:.2f}")


if __name__ == "__main__":
    main()