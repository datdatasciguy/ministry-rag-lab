"""Score privately reviewed lexical and hybrid rankings without printing passages."""

import argparse
import json
import math
from pathlib import Path


def read_reviews(path):
    seen = set()
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                review = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Line {line_number}: invalid JSON") from error
            if not isinstance(review, dict) or not isinstance(review.get("query_id"), str):
                raise ValueError(f"Line {line_number}: query_id must be a string")
            if not review["query_id"] or review["query_id"] in seen:
                raise ValueError(f"Line {line_number}: empty or repeated query_id")
            seen.add(review["query_id"])
            for mode in ("lexical", "hybrid"):
                ids = review.get(f"{mode}_ids")
                if not isinstance(ids, list) or any(not isinstance(item, int) or isinstance(item, bool) for item in ids):
                    raise ValueError(f"Line {line_number}: {mode}_ids must be integer IDs")
                if len(ids) != len(set(ids)):
                    raise ValueError(f"Line {line_number}: repeated ID in {mode}_ids")
            labels = review.get("relevance")
            if not isinstance(labels, dict) or any(
                not key.isdecimal() or not isinstance(grade, int) or isinstance(grade, bool) or grade not in range(4)
                for key, grade in labels.items()
            ):
                raise ValueError(f"Line {line_number}: relevance must map ID strings to grades 0–3")
            candidate_ids = set(review["lexical_ids"] + review["hybrid_ids"])
            if any(int(key) not in candidate_ids or str(int(key)) != key for key in labels):
                raise ValueError(f"Line {line_number}: relevance contains an ID outside the ranked candidates")
            yield review


def scores(ids, labels, limit):
    ranked = ids[:limit]
    if any(str(item) not in labels for item in ranked):
        return None
    grades = [labels[str(item)] for item in ranked]
    gains = [(2 ** grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(grades)]
    ideal = sorted(labels.values(), reverse=True)[:limit]
    ideal_gain = sum((2 ** grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(ideal))
    first = next((1 / (rank + 1) for rank, grade in enumerate(grades) if grade > 0), 0)
    return {"precision": sum(grade > 0 for grade in grades) / limit,
            "ndcg": sum(gains) / ideal_gain if ideal_gain else 0,
            "mrr": first}


def evaluate(path, limit):
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")
    totals = {mode: {metric: 0.0 for metric in ("precision", "ndcg", "mrr")}
              for mode in ("lexical", "hybrid")}
    reviewed = skipped = 0
    for review in read_reviews(path):
        labels = review["relevance"]
        candidate_ids = set(review["lexical_ids"] + review["hybrid_ids"])
        if not candidate_ids or any(str(item) not in labels for item in candidate_ids):
            skipped += 1
            continue
        pair = {mode: scores(review[f"{mode}_ids"], labels, limit)
                for mode in totals}
        if any(value is None for value in pair.values()):
            skipped += 1
            continue
        reviewed += 1
        for mode, metrics in pair.items():
            for name, value in metrics.items():
                totals[mode][name] += value
    if not reviewed:
        raise ValueError("no fully judged query pairs at this limit")
    means = {mode: {name + "_at_" + str(limit): round(value / reviewed, 4)
                    for name, value in metrics.items()}
             for mode, metrics in totals.items()}
    return {"fully_judged_pairs": reviewed, "skipped_unjudged_pairs": skipped,
            "lexical": means["lexical"], "hybrid": means["hybrid"],
            "hybrid_minus_lexical": {name: round(means["hybrid"][name] - value, 4)
                                     for name, value in means["lexical"].items()}}


def main():
    parser = argparse.ArgumentParser(description="Score locally reviewed retrieval rankings")
    parser.add_argument("reviews", help="Private JSONL with query_id, lexical_ids, hybrid_ids, and relevance")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    try:
        print(json.dumps(evaluate(args.reviews, args.limit), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
