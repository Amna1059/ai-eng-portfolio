# Document Q&A: RAG with Hybrid Search and Reranking

Upload a PDF, DOCX, TXT or Markdown file and ask questions about it. Answers are generated from passages retrieved from your document, and the passages are returned as sources.

The retrieval step was improved with **hybrid search** and **cross-encoder reranking**, and each change was **measured against a baseline**.

![The app answering a question about an uploaded document, with source passages](screenshot.png)

## Results

Four retrieval setups on the same 20 questions over 51 chunks:

| Setup | Hit Rate@6 | Top-1 hit rate | MRR@6 | Median retrieval time |
|---|---|---|---|---|
| Baseline (embeddings) | 0.95 | 0.35 | 0.59 | 0.52 s |
| Hybrid (BM25 + embeddings) | 0.95 | 0.60 | 0.73 | 0.76 s |
| Embeddings + reranking | 0.95 | **0.70** | **0.78** | 1.52 s |
| Hybrid + reranking | 0.95 | **0.70** | **0.78** | 1.39 s |

**Takeaway:** on this test set, reranking doubled the number of questions with the correct passage ranked first (7 to 14 of 20), at the cost of roughly one extra second per search. Hit rate did not change: the gain was in ranking.

## How it works

```
Load:  document -> split into chunks -> embed -> store in Chroma

Ask:   question -+-> embedding search (top 20) -+-> rank fusion -> rerank -> top 6 -> LLM -> answer + sources
                 +-> BM25 search (top 20) ------+
```

| Part | Choice |
|---|---|
| Chunking | Up to 1000 characters, up to 200 overlap |
| Embeddings | Gemini `gemini-embedding-2-preview` |
| Vector store | Chroma |
| Keyword search | BM25 (`rank_bm25`) with a tokenizer that also splits `snake_case` names |
| Fusion | Reciprocal rank fusion |
| Reranker | `cross-encoder/ms-marco-MiniLM-L6-v2` |
| Answer model | `gpt-5-mini` on Azure AI Foundry |
| Backend | Python, FastAPI, LangChain |

- **Why hybrid:** embeddings match meaning, while BM25 matches exact terms such as error codes and function names.
- **Why reranking:** a cross-encoder reads the question and a passage together. It is slower, so it only scores 20 candidates.
- **Summary questions** (for example "summarize this document") skip retrieval and send the document text, up to 30,000 characters.

## Security measures

- File type checked by extension and file content, with a 10 MB size limit
- Questions limited to 2,000 characters
- CORS restricted to allowed origins
- Raw uploads deleted after processing
- A separate Chroma collection for each session
- Prompt-injection mitigation: document text is marked as data and the model is told to ignore instructions inside it

These reduce risk but do not make the app production-ready (see Limitations).

## Evaluation

**Method**

- Documents: 6 pages from the [FastAPI documentation](https://github.com/fastapi/fastapi) (MIT license), in `portfolio_docs/`
- Questions: 20, in `eval_questions.json`, each with a phrase that identifies the correct passage. They were drafted with AI assistance, and a script confirmed that each phrase appears exactly once in the documents.
- All setups share the same documents, chunks, embedding model and top 6. Only the search method changes.
- **Hit Rate@6:** correct passage is in the top 6. **Top-1:** it is ranked first. **MRR@6:** average of 1 / position (0 if missing).
- Time covers retrieval only, including the query embedding API call, after one warm-up search.

**Compared with the baseline**

| Setup | Questions ranked higher | Unchanged | Ranked lower |
|---|---|---|---|
| Hybrid | 8 | 11 | 1 |
| Reranking | 10 | 7 | 3 |

**Where it fails**

- "Which library checks the data types behind the scenes?": reranking moved the correct passage out of the top 6, with and without hybrid.
- "Which setting lets me allow websites using a text pattern?": hybrid alone lost the correct passage.
- "How do I force the caller to supply a value in the URL?": the baseline missed it, and the other three setups found it.

**What these results do not show**

- 20 questions is a small set: one question changes a score by 0.05.
- One document set and one timing run.
- Only retrieval was measured, not the correctness of generated answers.
- Hybrid added no further gain in these scores when combined with reranking. The app keeps it so exact terms are also searched.

## Getting started

Developed with Python 3.14 on Windows.

```powershell
git clone https://github.com/Amna1059/ai-eng-portfolio.git
cd ai-eng-portfolio
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a `.env` file in the project root:

```
GEMINI_API_KEY=your-gemini-api-key
AZURE_OPENAI_API_KEY=your-azure-key
```

In `rag_engine.py`, set `base_url` and `model` to your own Azure deployment.

The first search downloads the reranking model (about 91 MB).

**Ask questions in the terminal**

```powershell
.\venv\Scripts\python.exe rag_engine.py
```

**Run the API**

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --reload
```

Then open `http://localhost:8000/docs`.

| Endpoint | Purpose |
|---|---|
| `POST /upload` | Upload a document and get a `session_id` |
| `POST /ask` | Ask a question about that document |
| `DELETE /session/{session_id}` | Clear a session |

**Run the evaluation** (takes over 4 minutes because it pauses between setups to respect API rate limits)

```powershell
.\venv\Scripts\python.exe evaluate.py
```

## Project structure

| File | Contents |
|---|---|
| `main.py` | FastAPI app and upload checks |
| `rag_engine.py` | Loading, chunking, embedding and answering |
| `retrieval.py` | Embedding search, BM25, fusion and reranking |
| `evaluate.py` | Retrieval evaluation |
| `chat.py` | Small standalone Gemini API example |

A React frontend lives in a separate repository: [rag-frontend](https://github.com/Amna1059/rag-frontend).

## Limitations and next steps

- No authentication or rate limiting
- Sessions are kept in memory and lost on restart
- The BM25 index is rebuilt for every question, which will not scale to large collections
- Next: evaluate answer correctness, analyse failed questions, and test on more documents

## Author

**Amna Iftikhar**, BSc Computer Science, LUMS
[LinkedIn](https://www.linkedin.com/in/amna1059/) · [GitHub](https://github.com/Amna1059)
