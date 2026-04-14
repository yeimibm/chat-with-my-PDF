# CHAT WITH MY PDF con Vectors & Vector Store  (RAG)

## Flujo del sistema

```mermaid
flowchart TD
    A[Usuario sube un PDF] --> B[Extraccion de texto con PyPDFLoader]
    B --> C[Division del texto en chunks]
    C --> D[Generacion de embeddings con text-embedding-3-large]
    D --> E[Almacenamiento de vectores en PostgreSQL con pgvector]
    E --> F[Usuario hace una pregunta]
    F --> G[La pregunta se convierte en embedding]
    G --> H[Busqueda semantica de chunks similares]
    H --> I[Recuperacion de contexto relevante]
    I --> J[El LLM gpt-4o-mini responde usando ese contexto]
    J --> K[Se muestran respuesta, paginas y fragmentos recuperados]
```

## Pasos del pipeline

```mermaid
flowchart LR
    A[PDF] --> B[Texto extraido]
    B --> C[Chunks]
    C --> D[Embeddings]
    D --> E[Vector Store]
    E --> F[Semantic Search]
    F --> G[Contexto recuperado]
    G --> H[LLM]
    H --> I[Respuesta final]
```

## requisitos 

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (package manager)
- PostgreSQL with the `pgvector` extension enabled
- An OpenAI API key

## Setup

1. **Install dependencies**

   ```bash
   uv sync
   ```

2. **Configure environment variables**

   Create a `.env` file in this directory:

   ```bash
   OPENAI_API_KEY=sk-your-key-here
   PGVECTOR_CONNECTION=postgresql+psycopg://postgres:postgres@localhost:5434/week_8
   ```

3. **Set up PostgreSQL with pgvector**

   Run a PostgreSQL container with pgvector already enabled:

   ```bash
   docker run -d \
     --name pgvector \
     -e POSTGRES_PASSWORD=postgres \
     -e POSTGRES_DB=week_8 \
     -p 5434:5432 \
     pgvector/pgvector:pg18-trixie
   ```

   The scripts use `PGVECTOR_CONNECTION` from `.env`.

## Running

### Ingest the PDF into the vector store

```bash
uv run ingestor.py
```


### Inicializar el  vector store

```bash
uv run query.py
```


construir los contenedores :

```bash
docker compose up --build
```

Then open `http://localhost:5176`.
