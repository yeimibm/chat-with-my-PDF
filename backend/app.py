from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.rag_core import (
    DocumentStore,
    ask_document,
    create_document_from_upload,
    ingest_document,
    record_to_dict,
)


class AskRequest(BaseModel):
    question: str


app = FastAPI(title="Week 8 PDF Chat API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/documents")
def list_documents():
    documents = [record_to_dict(doc) for doc in DocumentStore().list_documents()]
    return {"documents": documents}


@app.get("/documents/{document_id}")
def get_document(document_id: str):
    try:
        document = DocumentStore().get(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"document": record_to_dict(document)}


@app.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Solo se permiten archivos PDF.")

    suffix = Path(file.filename).suffix or ".pdf"
    with NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_path = Path(temp_file.name)
        while chunk := await file.read(1024 * 1024):
            temp_file.write(chunk)

    try:
        document = create_document_from_upload(temp_path, file.filename)
    finally:
        temp_path.unlink(missing_ok=True)

    return {"document": record_to_dict(document)}


@app.post("/documents/{document_id}/process")
def process_document(document_id: str):
    try:
        document = ingest_document(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if document.status == "error":
        raise HTTPException(
            status_code=400,
            detail=document.error_message or "No fue posible procesar el PDF.",
        )

    return {"document": record_to_dict(document)}


@app.post("/documents/{document_id}/ask")
def ask_question(document_id: str, payload: AskRequest):
    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="La pregunta no puede ir vacia.")

    try:
        result = ask_document(document_id, payload.question.strip())
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return result
