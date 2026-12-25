"""Summarize private human answer ratings without printing questions or passages."""

import argparse
import json
from collections import Counter
from pathlib import Path


LABELS = {
    False: {0: "unsupported", 1: "mixed_or_incomplete", 2: "supported"},
    True: {0: "unwarranted", 3: "appropriate"},
}


def read_ratings(path):
    seen = set()
    fingerprint = None
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Line {number}: invalid JSON") from error
            if not isinstance(row, dict):
                raise ValueError(f"Line {number}: expected a rating object")
            query_id = row.get("query_id")
            current = row.get("review_fingerprint")
            abstain = row.get("abstain")
            grade = row.get("support_grade")
            if not isinstance(query_id, str) or not query_id or query_id in seen:
                raise ValueError(f"Line {number}: missing or repeated question ID")
            if not isinstance(current, str) or len(current) != 64 or any(
                char not in "0123456789abcdef" for char in current
            ):
                raise ValueError(f"Line {number}: invalid review fingerprint")
            if fingerprint is not None and current != fingerprint:
                raise ValueError("Ratings from different review pages need separate summaries")
            if "support_grade" not in row or type(abstain) is not bool:
                raise ValueError(f"Line {number}: grade does not fit answered or abstained status")
            if grade is not None and (type(grade) is not int or grade not in LABELS[abstain]):
                raise ValueError(f"Line {number}: grade does not fit answered or abstained status")
            seen.add(query_id)
            fingerprint = current
            yield query_id, abstain, grade
    if not seen:
        raise ValueError("A ratings file is empty")


def summarize(paths):
    paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
    if not paths:
        raise ValueError("Choose at least one ratings file")
    counts = {False: Counter(), True: Counter()}
    questions = 0
    seen = set()
    for path in paths:
        for query_id, abstain, grade in read_ratings(path):
            if query_id in seen:
                raise ValueError("A question appears in more than one ratings file")
            seen.add(query_id)
            questions += 1
            counts[abstain]["unrated" if grade is None else LABELS[abstain][grade]] += 1
    answered = {label: counts[False][label] for label in LABELS[False].values()}
    abstained = {label: counts[True][label] for label in LABELS[True].values()}
    answered["unrated"] = counts[False]["unrated"]
    abstained["unrated"] = counts[True]["unrated"]
    unrated = answered["unrated"] + abstained["unrated"]
    return {"status": "complete" if not unrated else "incomplete", "batches": len(paths),
            "questions": questions, "rated": questions - unrated, "unrated": unrated,
            "answered": answered, "abstained": abstained,
            "limitation": "Counts describe these human ratings only; they do not establish corpus-wide answer quality."}


def main():
    parser = argparse.ArgumentParser(description="Summarize local human answer-support ratings")
    parser.add_argument("ratings", nargs="+", help="Private JSONL files exported by answer-support review pages")
    args = parser.parse_args()
    try:
        print(json.dumps(summarize(args.ratings), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
