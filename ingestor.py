def main() -> None:
    try:
        from backend.rag_core import run_default_ingestion

        document = run_default_ingestion()
        print("Documento procesado correctamente.")
        print(f"Titulo: {document['title']}")
        print(f"Paginas: {document['page_count']}")
        print(f"Chunks: {document['chunk_count']}")
    except Exception as exc:
        print("No fue posible procesar el archivo PDF de forma controlada.")
        print(f"Detalle: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
