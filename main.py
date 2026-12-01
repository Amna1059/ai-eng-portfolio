from typing import List, Optional
import os
import uuid

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from rag_engine import build_rag_pipeline, ask_question

load_dotenv()
MAX_FILE_SIZE= 10*1024*1024
app = FastAPI(title="Document Q&A API")

# SECURITY: only our own frontend may call this API (not any website).
# Override with ALLOWED_ORIGINS in .env (comma-separated) when deploying.
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)

# session_id -> {retriever, llm, full_text, vectorstore, num_chunks, filename}
sessions = {}

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

def content_matches_extension(ext, head):
    if ext == ".pdf":
        return head.startswith(b"%PDF")   # every real PDF starts like this
    if ext == ".docx":
        return head.startswith(b"PK")     # .docx files are zip archives
    if ext in (".txt", ".md"):
        return b"\x00" not in head        # plain text has no null bytes
    return False

class AskRequest(BaseModel):
    session_id: str
    # SECURITY: reject empty or very long questions (max 2,000 characters)
    question: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    page: Optional[int] = None
    snippet: str


class AskResponse(BaseModel):
    answer: str
    sources: List[Source]  # FIX 3: real sources instead of just a count


class UploadResponse(BaseModel):
    session_id: str
    filename: str
    chunks_created: int
    message: str


@app.get("/")
def root():
    return {"status": "Document Q&A API is running"}


@app.post("/upload", response_model=UploadResponse)
async def upload_document(file: UploadFile = File(...)):
    # Validate file type
    original_name = os.path.basename(file.filename or "")
    ext = os.path.splitext(original_name)[1].lower()
    if ext not in {".pdf", ".docx", ".txt", ".md"}:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, TXT and MD files are supported")

    session_id = uuid.uuid4().hex
    file_path = os.path.join(UPLOAD_DIR, f"{session_id}{ext}")

    contents= await file.read(MAX_FILE_SIZE + 1)
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File is too large (max 10 MB)")
    if not contents:
        raise HTTPException(status_code=400, detail="File is empty")
    if not content_matches_extension(ext, contents[:2048]):
        raise HTTPException(status_code=400, detail="File content does not match its type")
    with open(file_path, "wb") as buffer:
        buffer.write(contents)

    try:
        pipeline = build_rag_pipeline(file_path, session_id)
    except Exception as e:
        print(f"Failed to process document: {e}")  # full error only in server logs
        raise HTTPException(status_code=500, detail="Failed to process document")
    finally:
        # SECURITY: the text is now in Chroma, so the raw upload isn't needed
        if os.path.exists(file_path):
            os.remove(file_path)

    sessions[session_id] = {**pipeline, "filename": original_name}

    return UploadResponse(
        session_id=session_id,
        filename=original_name,
        chunks_created=pipeline["num_chunks"],  # FIX 2: real chunk count
        message="Document processed successfully. You can now ask questions.",
    )


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
    if request.session_id not in sessions:
        raise HTTPException(status_code=404, detail="Session not found. Please upload a document first.")

    session = sessions[request.session_id]
    answer, sources = ask_question(
        request.question,
        session["retriever"],
        session["llm"],
        session["full_text"],
    )

    return AskResponse(answer=answer, sources=sources)


@app.delete("/session/{session_id}")
def clear_session(session_id: str):
    session = sessions.pop(session_id, None)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    # FIX 4: delete this session's chunks from Chroma so old documents don't pile up
    try:
        session["vectorstore"].delete_collection()
    except Exception as e:
        print(f"Could not delete collection: {e}")
    return {"message": "Session cleared"}
