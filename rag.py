import argparse
import json
import sqlite3
from collections import Counter

from local_model import generate
from model_options import model_profile, read_settings
from search import SearchIndex, build_index, extend_index

def main():
    parser = argparse.ArgumentParser(description="Search local books and ask a local model about passages.")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("--source", action="append", required=True)
    build.add_argument("--index", required=True)
    build.add_argument("--embedding-model")
    build.add_argument("--resume", action="store_true")
    extend = commands.add_parser("extend", help="Add new titles to a new copy of an index")
    extend.add_argument("--base", required=True)
    extend.add_argument("--source", action="append", required=True)
    extend.add_argument("--index", required=True)
    for name in ("search", "ask", "compare"):
        query = commands.add_parser(name)
        query.add_argument("question")
        query.add_argument("--index", required=True)
        if name != "compare":
            query.add_argument("--mode", choices=["lexical", "hybrid"], default="lexical")
        query.add_argument("--book", default="")
        query.add_argument("--author", choices=["auto", "all", "Witness Lee", "Watchman Nee"], default="auto")
        query.add_argument("--collection", choices=["all", "ministry", "bible", "notes", "balanced"], default="all")
        query.add_argument("--limit", type=int, default=None if name == "ask" else 6,
                           help="Passages to return (search/compare: 1–100; ask: 1–40)")
        if name == "search":
            query.add_argument("--ids-only", action="store_true",
                               help="Return ranked passage IDs and source counts without passage text")
        if name == "ask":
            query.add_argument("--model")
            query.add_argument("--length", choices=["short", "medium", "detailed", "custom"], default="medium")
            query.add_argument("--words", type=int, default=250, help="Custom word target (50–1,500)")
    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build_index(args.source, args.index, args.embedding_model, resume=args.resume)
        elif args.command == "extend":
            result = extend_index(args.base, args.source, args.index)
        else:
            model = (args.model or read_settings().get("model", "qwen2.5:7b")) if args.command == "ask" else ""
            limit = args.limit if args.limit is not None else min(8, model_profile(model)["sources"])
            index = SearchIndex(args.index)
            if args.command == "compare":
                if not index.manifest["embedding_model"]:
                    raise ValueError("Build an index with embeddings to compare retrieval modes")
                lexical = index.search(args.question, "lexical", limit, args.book, args.author, args.collection)
                hybrid = index.search(args.question, "hybrid", limit, args.book, args.author, args.collection)
                lexical_ids = [hit["id"] for hit in lexical]
                hybrid_ids = [hit["id"] for hit in hybrid]
                result = {"lexical_ids": lexical_ids, "hybrid_ids": hybrid_ids,
                          "overlap_at_limit": len(set(lexical_ids) & set(hybrid_ids)),
                          "lexical_source_counts": dict(Counter(hit["kind"] for hit in lexical)),
                          "hybrid_source_counts": dict(Counter(hit["kind"] for hit in hybrid))}
            else:
                hits = index.search(args.question, args.mode, limit, args.book, args.author, args.collection)
                if args.command == "search" and args.ids_only:
                    result = {"passage_ids": [hit["id"] for hit in hits],
                              "source_counts": dict(Counter(hit["kind"] for hit in hits))}
                else:
                    result = generate(args.question, hits, model, args.length, args.words) if args.command == "ask" and hits else {"sources": hits}
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
        parser.exit(1, str(error) + "\n")

if __name__ == "__main__":
    main()
