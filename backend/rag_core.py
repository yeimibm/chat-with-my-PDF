import json
import os
import re
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter


load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BASE_DIR / "backend" / "data" / "uploads"
STATE_DIR = BASE_DIR / "backend" / "data" / "state"
DOCUMENTS_STATE_PATH = STATE_DIR / "documents.json"
DEFAULT_PGVECTOR_CONNECTION = (
    "postgresql+psycopg://postgres:postgres@localhost:5434/week_8"
)
DEFAULT_QUERY = "¿Qué normas especiales existen para el trabajo femenino y infantil?"
MAX_RESULTS = 4
MIN_RELEVANCE_SCORE = 0.2


@dataclass
class ProcessingStep:
    key: str
    label: str
    status: str = "pending"


@dataclass
class DocumentRecord:
    id: str
    title: str
    original_filename: str
    stored_filename: str
    status: str
    created_at: str
    updated_at: str
    collection_name: str
    file_path: str
    file_size: int
    page_count: int | None = None
    chunk_count: int | None = None
    error_message: str | None = None
    last_answer: str | None = None
    last_question: str | None = None
    summary: str | None = None
    summary_pages: list[int] = field(default_factory=list)
    suggested_questions: list[str] = field(default_factory=list)
    steps: list[ProcessingStep] = field(default_factory=list)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_storage() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not DOCUMENTS_STATE_PATH.exists():
        DOCUMENTS_STATE_PATH.write_text("[]", encoding="utf-8")


def sanitize_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", name)


def build_collection_name(document_id: str) -> str:
    return f"pdf_chat_{document_id.replace('-', '_')}"


def default_steps() -> list[ProcessingStep]:
    return [
        ProcessingStep(key="extract_text", label="Extrayendo texto"),
        ProcessingStep(key="split_chunks", label="Dividiendo en chunks"),
        ProcessingStep(key="create_embeddings", label="Creando embeddings"),
        ProcessingStep(key="store_vectors", label="Guardando en PGVector"),
    ]


def record_to_dict(record: DocumentRecord) -> dict[str, Any]:
    data = asdict(record)
    data["steps"] = [asdict(step) for step in record.steps]
    return data


def record_from_dict(payload: dict[str, Any]) -> DocumentRecord:
    return DocumentRecord(
        **{
            **payload,
            "steps": [ProcessingStep(**step) for step in payload.get("steps", [])],
        }
    )


class DocumentStore:
    def __init__(self, state_path: Path = DOCUMENTS_STATE_PATH):
        ensure_storage()
        self.state_path = state_path

    def all(self) -> list[DocumentRecord]:
        payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        return [record_from_dict(item) for item in payload]

    def save_all(self, records: list[DocumentRecord]) -> None:
        payload = [record_to_dict(record) for record in records]
        self.state_path.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )

    def list_documents(self) -> list[DocumentRecord]:
        return sorted(self.all(), key=lambda item: item.updated_at, reverse=True)

    def get(self, document_id: str) -> DocumentRecord:
        for record in self.all():
            if record.id == document_id:
                return record
        raise FileNotFoundError(f"No se encontro el documento con id {document_id}")

    def upsert(self, record: DocumentRecord) -> DocumentRecord:
        records = self.all()
        replaced = False
        for index, current in enumerate(records):
            if current.id == record.id:
                records[index] = record
                replaced = True
                break
        if not replaced:
            records.append(record)
        self.save_all(records)
        return record


def get_connection() -> str:
    return os.getenv("PGVECTOR_CONNECTION", DEFAULT_PGVECTOR_CONNECTION)


def build_vector_store(collection_name: str, pre_delete_collection: bool = False) -> PGVector:
    embeddings = OpenAIEmbeddings(model="text-embedding-3-large")
    return PGVector(
        embeddings=embeddings,
        collection_name=collection_name,
        connection=get_connection(),
        pre_delete_collection=pre_delete_collection,
    )


def create_document_from_upload(source_path: Path, original_filename: str) -> DocumentRecord:
    ensure_storage()
    document_id = str(uuid.uuid4())
    safe_name = sanitize_filename(original_filename)
    stored_filename = f"{document_id}_{safe_name}"
    destination = UPLOADS_DIR / stored_filename
    shutil.copy2(source_path, destination)

    record = DocumentRecord(
        id=document_id,
        title=Path(original_filename).stem,
        original_filename=original_filename,
        stored_filename=stored_filename,
        status="uploaded",
        created_at=utc_now(),
        updated_at=utc_now(),
        collection_name=build_collection_name(document_id),
        file_path=str(destination),
        file_size=destination.stat().st_size,
        steps=default_steps(),
    )
    return DocumentStore().upsert(record)


def set_step_status(record: DocumentRecord, step_key: str, status: str) -> DocumentRecord:
    for step in record.steps:
        if step.key == step_key:
            step.status = status
    record.updated_at = utc_now()
    return DocumentStore().upsert(record)


def mark_document_status(record: DocumentRecord, status: str, error_message: str | None = None) -> DocumentRecord:
    record.status = status
    record.error_message = error_message
    record.updated_at = utc_now()
    return DocumentStore().upsert(record)


def load_documents_from_pdf(file_path: Path):
    if not file_path.exists():
        raise FileNotFoundError(f"No se encontro el archivo: {file_path}")
    if file_path.stat().st_size == 0:
        raise ValueError(f"El archivo esta vacio: {file_path.name}")

    loader = PyPDFLoader(str(file_path))
    docs = loader.load()
    if not docs:
        raise ValueError("El PDF no contiene paginas o no pudo extraerse texto.")
    return docs


def build_intro_context(docs: list[Any], max_pages: int = 5) -> tuple[str, list[int]]:
    selected_docs = docs[:max_pages]
    page_numbers = [
        int(doc.metadata.get("page", idx)) + 1
        for idx, doc in enumerate(selected_docs)
    ]
    context_parts = []
    for page_number, doc in zip(page_numbers, selected_docs):
        snippet = " ".join(doc.page_content.split())
        context_parts.append(f"[p.{page_number}] {snippet}")
    return "\n\n".join(context_parts), page_numbers


def generate_document_overview(docs: list[Any]) -> tuple[str, list[str], list[int]]:
    context, page_numbers = build_intro_context(docs, max_pages=5)
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    prompt = ChatPromptTemplate.from_template(
        """
Analiza solo el contexto dado, que corresponde a las primeras paginas de un PDF.

Devuelve exactamente este formato:
RESUMEN:
- punto 1 con citas [p.X]
- punto 2 con citas [p.X]
- punto 3 con citas [p.X]

PREGUNTAS:
- pregunta 1
- pregunta 2
- pregunta 3
- pregunta 4

Reglas:
- No inventes informacion.
- Resume de forma breve y util.
- Cada punto del resumen debe citar al menos una pagina en formato [p.X].
- Las preguntas sugeridas deben ser concretas y responderse potencialmente con el documento.
- Responde en espanol.

Contexto:
{context}
"""
    )
    response = llm.invoke(prompt.format_messages(context=context))
    text = response.content.strip()

    summary_lines: list[str] = []
    question_lines: list[str] = []
    current_section = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper().rstrip(":")
        if upper == "RESUMEN":
            current_section = "summary"
            continue
        if upper == "PREGUNTAS":
            current_section = "questions"
            continue
        if line.startswith("-"):
            cleaned = line[1:].strip()
            if current_section == "summary":
                summary_lines.append(cleaned)
            elif current_section == "questions":
                question_lines.append(cleaned)

    summary = "\n".join(f"- {line}" for line in summary_lines[:4]).strip()
    suggested_questions = question_lines[:4]

    if not summary:
        summary = (
            "No fue posible sintetizar un resumen inicial con las primeras paginas "
            "del documento."
        )

    return summary, suggested_questions, page_numbers


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def dedupe_questions(candidates: list[str], excluded: set[str], minimum: int = 3) -> list[str]:
    unique: list[str] = []
    seen = set(excluded)
    for candidate in candidates:
        cleaned = candidate.strip()
        normalized = normalize_question(cleaned)
        if not cleaned or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(cleaned)
        if len(unique) >= minimum:
            break
    return unique


def generate_follow_up_questions(
    question: str,
    fragments: list[dict[str, Any]],
    previous_suggestions: list[str],
) -> list[str]:
    excerpt = "\n\n".join(
        (
            f"[p.{fragment['reference']['page']}] {fragment['snippet']}"
            if fragment["reference"]["page"] is not None
            else fragment["snippet"]
        )
        for fragment in fragments[:3]
    )
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.2)
    prompt = ChatPromptTemplate.from_template(
        """
Genera preguntas de seguimiento para un usuario que esta explorando un PDF.

Reglas:
- Devuelve solo preguntas, una por linea.
- Minimo 5 preguntas.
- No repitas la pregunta actual.
- No reformules preguntas ya sugeridas.
- Las preguntas deben poder responderse con el documento.
- Responde en espanol.

Pregunta actual:
{question}

Preguntas ya sugeridas:
{previous_suggestions}

Contexto recuperado:
{excerpt}
"""
    )
    response = llm.invoke(
        prompt.format_messages(
            question=question,
            previous_suggestions="\n".join(previous_suggestions) or "Ninguna",
            excerpt=excerpt or "Sin contexto recuperado.",
        )
    )
    candidates = [
        line.lstrip("-").strip()
        for line in response.content.splitlines()
        if line.strip()
    ]
    excluded = {normalize_question(question), *map(normalize_question, previous_suggestions)}
    follow_ups = dedupe_questions(candidates, excluded, minimum=3)

    if len(follow_ups) < 3:
        fallback_candidates = [
            "¿Que secciones del documento amplian este punto?",
            "¿Que excepciones o condiciones menciona el documento sobre este tema?",
            "¿En que paginas se desarrolla con mas detalle este asunto?",
            "¿Que obligaciones, derechos o restricciones aparecen relacionadas con esta respuesta?",
            "¿Que conceptos del documento se conectan con esta pregunta?",
        ]
        follow_ups = dedupe_questions(follow_ups + fallback_candidates, excluded, minimum=3)

    return follow_ups


def ingest_document(document_id: str) -> DocumentRecord:
    store = DocumentStore()
    record = store.get(document_id)
    file_path = Path(record.file_path)

    try:
        mark_document_status(record, "processing")
        set_step_status(record, "extract_text", "active")
        docs = load_documents_from_pdf(file_path)
        set_step_status(record, "extract_text", "done")

        set_step_status(record, "split_chunks", "active")
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            add_start_index=True,
        )
        chunks = text_splitter.split_documents(docs)
        if not chunks:
            raise ValueError("No se pudieron generar fragmentos a partir del PDF.")
        set_step_status(record, "split_chunks", "done")

        set_step_status(record, "create_embeddings", "active")
        vector_store = build_vector_store(
            collection_name=record.collection_name,
            pre_delete_collection=True,
        )
        set_step_status(record, "create_embeddings", "done")

        set_step_status(record, "store_vectors", "active")
        vector_store.add_documents(documents=chunks)
        set_step_status(record, "store_vectors", "done")

        summary, suggested_questions, summary_pages = generate_document_overview(docs)

        record.page_count = len(docs)
        record.chunk_count = len(chunks)
        record.summary = summary
        record.summary_pages = summary_pages
        record.suggested_questions = suggested_questions
        record.status = "processed"
        record.error_message = None
        record.updated_at = utc_now()
        return store.upsert(record)
    except Exception as exc:
        record.status = "error"
        record.error_message = str(exc)
        record.updated_at = utc_now()
        for step in record.steps:
            if step.status == "active":
                step.status = "error"
        return store.upsert(record)


def format_reference(index: int, document) -> dict[str, Any]:
    source = Path(document.metadata.get("source", "fuente_desconocida")).name
    page = document.metadata.get("page")
    page_label = f"p. {page + 1}" if isinstance(page, int) else "p. ?"
    return {
        "index": index,
        "source": source,
        "page": page + 1 if isinstance(page, int) else None,
        "page_label": page_label,
    }


def ask_document(document_id: str, question: str) -> dict[str, Any]:
    store = DocumentStore()
    record = store.get(document_id)
    if record.status != "processed":
        raise ValueError("El documento aun no esta procesado.")

    vector_store = build_vector_store(collection_name=record.collection_name)
    scored_documents = vector_store.similarity_search_with_relevance_scores(
        query=question,
        k=MAX_RESULTS,
    )

    fragments = []
    strong_matches = []
    for index, (document, score) in enumerate(scored_documents, start=1):
        reference = format_reference(index, document)
        snippet = " ".join(document.page_content.split())
        fragment = {
            "id": f"{record.id}-{index}",
            "score": round(float(score), 3),
            "score_percent": max(1, min(99, int(score * 100))),
            "snippet": snippet,
            "reference": reference,
        }
        fragments.append(fragment)
        if score >= MIN_RELEVANCE_SCORE:
            strong_matches.append((document, score, fragment))

    if not fragments:
        answer = "No se encontraron fragmentos en la base vectorial para responder."
        cautious = True
    elif not strong_matches:
        answer = (
            "No encontre suficiente contexto confiable en los fragmentos recuperados "
            "para responder sin inventar informacion."
        )
        cautious = True
    else:
        prompt = ChatPromptTemplate.from_template(
            """
Responde la pregunta usando solo el contexto proporcionado.
Si el contexto no alcanza para responder con seguridad, di exactamente:
"No encontre suficiente contexto en el documento para responder con seguridad."

Pregunta:
{question}

Contexto:
{context}

Instrucciones:
- No inventes datos.
- Responde en espanol.
- Genera la respuesta en texto plano.
- No uses encabezados Markdown, ni listas con guiones, ni numeraciones.
- El tema principal debe escribirse en MAYUSCULAS y entre **doble asterisco**.
- Cuando aparezca un subtema importante, inicia el parrafo con **Subtema** en negritas.
- Usa parrafos separados por doble salto de linea.
- Integra las referencias de pagina dentro del texto en formato (p. X).
"""
        )
        context = "\n\n".join(
            (
                f"[{fragment['reference']['index']}] "
                f"{fragment['reference']['source']} "
                f"({fragment['reference']['page_label']}) | "
                f"score={score:.3f}\n"
                f"{' '.join(document.page_content.split())}"
            )
            for document, score, fragment in strong_matches
        )
        llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
        response = llm.invoke(
            prompt.format_messages(question=question, context=context)
        )
        answer = response.content
        cautious = "No encontre suficiente contexto" in answer

    suggested_questions = generate_follow_up_questions(
        question=question,
        fragments=fragments,
        previous_suggestions=record.suggested_questions,
    )

    record.last_question = question
    record.last_answer = answer
    record.suggested_questions = suggested_questions
    record.updated_at = utc_now()
    store.upsert(record)

    return {
        "document": record_to_dict(record),
        "question": question,
        "answer": answer,
        "cautious": cautious,
        "fragments": fragments,
        "pages": sorted(
            {
                fragment["reference"]["page"]
                for fragment in fragments
                if fragment["reference"]["page"] is not None
            }
        ),
    }


def run_default_ingestion() -> dict[str, Any]:
    docs_dir = BASE_DIR / "docs"
    pdf_candidates = list(docs_dir.glob("*.pdf"))
    if not pdf_candidates:
        raise FileNotFoundError("No se encontro ningun PDF dentro de docs/.")

    sample = pdf_candidates[0]
    record = create_document_from_upload(sample, sample.name)
    processed = ingest_document(record.id)
    return record_to_dict(processed)


def run_default_query(question: str = DEFAULT_QUERY) -> dict[str, Any]:
    store = DocumentStore()
    documents = store.list_documents()
    processed = next((doc for doc in documents if doc.status == "processed"), None)
    if not processed:
        raise ValueError("No hay documentos procesados. Ejecuta primero la ingesta.")
    return ask_document(processed.id, question)
