import sys

def get_question() -> str:
    if len(sys.argv) > 1:
        return " ".join(sys.argv[1:]).strip()
    from backend.rag_core import DEFAULT_QUERY

    return DEFAULT_QUERY


def main() -> None:
    question = get_question()

    try:
        from backend.rag_core import run_default_query

        result = run_default_query(question)
        print("Respuesta:")
        print(result["answer"])
        print("\nFragmentos recuperados:")
        for fragment in result["fragments"]:
            reference = fragment["reference"]
            print(
                f"[{reference['index']}] {reference['source']} "
                f"({reference['page_label']}) | score={fragment['score']}"
            )
            print(fragment["snippet"][:300] + ("..." if len(fragment["snippet"]) > 300 else ""))
            print()
    except Exception as exc:
        print("No fue posible responder la consulta de forma controlada.")
        print(f"Detalle: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
