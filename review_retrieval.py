"""Make a private, offline page for grading real retrieval results."""

import argparse
import hashlib
import json
from pathlib import Path

from search import SearchIndex


PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local retrieval review</title>
<style>
body { max-width: 1000px; margin: 32px auto; padding: 0 18px; color: #1a2830; background: #f7f7f2; font: 16px/1.5 system-ui, sans-serif; }
header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
button { cursor: pointer; padding: 7px 11px; border: 1px solid #8a9ba1; border-radius: 5px; background: white; font: inherit; }
button:focus-visible { outline: 3px solid #246f8d; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; }
.candidate { margin: 16px 0; padding: 16px; border: 1px solid #c7d1cf; border-radius: 8px; background: white; }
.candidate h3 { margin: 0 0 5px; font-size: 18px; }
.meta { color: #4d6067; font-size: 14px; }
.excerpt { white-space: pre-wrap; overflow-wrap: anywhere; }
.grades { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.grades button[aria-pressed="true"] { background: #175b70; color: white; border-color: #175b70; }
.candidate[hidden] { display: none; }
#notice { min-height: 24px; color: #335d5a; }
</style>
<script id="reviews" type="application/json">__DATA__</script>
<header>
  <h1>Local retrieval review</h1>
  <div class="controls">
    <button id="previous">Previous</button><button id="next">Next</button>
    <button id="unfinished">Next unfinished</button>
    <label for="restore">Open saved ratings JSONL</label><input id="restore" type="file" accept=".jsonl,application/jsonl">
    <button id="save">Save ratings JSONL</button>
  </div>
</header>
<p>This page and its passages stay on this computer. Rate each distinct result once; shared hits appear once with both ranks.</p>
<p><strong>0</strong> irrelevant · <strong>1</strong> partly useful · <strong>2</strong> relevant · <strong>3</strong> directly supports the question</p>
<label><input id="unrated-only" type="checkbox"> Show unrated passages only</label>
<p id="progress"></p><h2 id="question"></h2><p id="notice" role="status"></p><main id="candidates"></main>
<script>
const reviews = JSON.parse(document.getElementById('reviews').textContent);
const grades = reviews.map(() => ({}));
let position = 0;
const el = (tag, text, className) => {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
};

function updateProgress() {
  const rated = grades.reduce((count, row) => count + Object.keys(row).length, 0);
  const total = reviews.reduce((count, review) => count + review.candidates.length, 0);
  document.getElementById('progress').textContent =
    `Question ${position + 1} of ${reviews.length} · ${Object.keys(grades[position]).length} of ${reviews[position].candidates.length} rated here · ${rated} of ${total} rated overall`;
}

function updateVisibility() {
  const onlyUnrated = document.getElementById('unrated-only').checked;
  const review = reviews[position];
  const cards = document.querySelectorAll('.candidate');
  cards.forEach((card, index) => {
    card.hidden = onlyUnrated && grades[position][review.candidates[index].id] !== undefined;
  });
  const remaining = [...cards].filter(card => !card.hidden).length;
  document.getElementById('notice').textContent = onlyUnrated && !remaining
    ? 'All passages on this question are rated. Choose Next unfinished to continue.' : '';
}

function render() {
  const review = reviews[position];
  updateProgress();
  document.getElementById('question').textContent = review.question;
  document.getElementById('previous').disabled = position === 0;
  document.getElementById('next').disabled = position === reviews.length - 1;
  const list = document.getElementById('candidates');
  list.replaceChildren();
  for (const hit of review.candidates) {
    const card = el('article', '', 'candidate');
    card.append(el('h3', hit.title + (hit.heading ? ' · ' + hit.heading : '')));
    card.append(el('p', `${hit.kind} · ${hit.author} · ${hit.ranks.join(' · ')}`, 'meta'));
    card.append(el('p', hit.text, 'excerpt'));
    const choices = el('div', '', 'grades');
    choices.append(el('span', 'Relevance: '));
    for (let grade = 0; grade <= 3; grade++) {
      const button = el('button', String(grade));
      button.type = 'button';
      button.setAttribute('aria-label', `Rate this passage ${grade} out of 3`);
      button.setAttribute('aria-pressed', String(grades[position][hit.id] === grade));
      button.addEventListener('click', () => {
        grades[position][hit.id] = grade;
        for (const choice of choices.querySelectorAll('button')) {
          choice.setAttribute('aria-pressed', String(choice === button));
        }
        updateProgress();
        updateVisibility();
      });
      choices.append(button);
    }
    card.append(choices);
    list.append(card);
  }
  updateVisibility();
}

document.getElementById('unrated-only').addEventListener('change', updateVisibility);

document.getElementById('previous').addEventListener('click', () => { position--; render(); });
document.getElementById('next').addEventListener('click', () => { position++; render(); });
document.getElementById('unfinished').addEventListener('click', () => {
  for (let offset = 1; offset <= reviews.length; offset++) {
    const next = (position + offset) % reviews.length;
    if (Object.keys(grades[next]).length < reviews[next].candidates.length) {
      position = next;
      render();
      document.getElementById('notice').textContent = 'Showing the next unfinished question.';
      return;
    }
  }
  document.getElementById('notice').textContent = 'All passages have a rating.';
});
document.getElementById('restore').addEventListener('change', async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 5_000_000) throw new Error('Ratings file is too large.');
    const rows = (await file.text()).split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line));
    if (rows.length !== reviews.length) throw new Error('Question count differs from this review page.');
    const restored = rows.map((row, index) => {
      const review = reviews[index];
      if (row.review_fingerprint !== review.review_fingerprint ||
          row.query_id !== review.query_id ||
          JSON.stringify(row.lexical_ids) !== JSON.stringify(review.lexical_ids) ||
          JSON.stringify(row.hybrid_ids) !== JSON.stringify(review.hybrid_ids)) {
        throw new Error('Question or ranked passages differ from this review page.');
      }
      const allowed = new Set(review.candidates.map(hit => String(hit.id)));
      if (!row.relevance || Array.isArray(row.relevance) || typeof row.relevance !== 'object' ||
          Object.entries(row.relevance).some(([id, grade]) =>
            !allowed.has(id) || !Number.isInteger(grade) || grade < 0 || grade > 3)) {
        throw new Error('Ratings must use this page’s passage IDs and grades 0–3.');
      }
      return row.relevance;
    });
    restored.forEach((ratings, index) => { grades[index] = ratings; });
    position = restored.findIndex((ratings, index) =>
      Object.keys(ratings).length < reviews[index].candidates.length);
    if (position < 0) position = 0;
    render();
    document.getElementById('notice').textContent = 'Ratings restored. Continue with the first unfinished question.';
  } catch (error) {
    document.getElementById('notice').textContent = 'Could not restore ratings: ' + error.message;
  }
  event.target.value = '';
});
document.getElementById('save').addEventListener('click', () => {
  const lines = reviews.map((review, index) => JSON.stringify({
    review_fingerprint: review.review_fingerprint,
    query_id: review.query_id,
    lexical_ids: review.lexical_ids,
    hybrid_ids: review.hybrid_ids,
    relevance: grades[index]
  })).join('\n') + '\n';
  const url = URL.createObjectURL(new Blob([lines], {type: 'application/jsonl'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'reviewed-rankings.jsonl';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  document.getElementById('notice').textContent = 'Saved ratings and ranked IDs only. Keep the download private.';
});
render();
</script>
</html>
"""


def read_queries(path):
    seen = set()
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Line {line_number}: invalid JSON") from error
            if not isinstance(row, dict) or not isinstance(row.get("query_id"), str) or not isinstance(row.get("question"), str):
                raise ValueError(f"Line {line_number}: query_id and question must be strings")
            if not row["query_id"] or row["query_id"] in seen or not row["question"].strip():
                raise ValueError(f"Line {line_number}: repeated ID or empty question")
            if any(not isinstance(row.get(key, ""), str) for key in ("book", "author", "collection")):
                raise ValueError(f"Line {line_number}: filters must be strings")
            seen.add(row["query_id"])
            yield row


def build_reviews(index, queries, limit):
    reviews = []
    for row in queries:
        search = lambda mode: index.search(row["question"], mode, limit, row.get("book", ""),
                                            row.get("author", "auto"), row.get("collection", "all"))
        lexical, hybrid = search("lexical"), search("hybrid")
        candidates = {}
        for mode, hits in (("lexical", lexical), ("hybrid", hybrid)):
            for rank, hit in enumerate(hits, 1):
                if hit["id"] not in candidates:
                    candidates[hit["id"]] = {key: hit[key] for key in ("id", "kind", "author", "title", "heading", "text")}
                    candidates[hit["id"]]["ranks"] = []
                candidates[hit["id"]]["ranks"].append(f"{mode} #{rank}")
        reviews.append({"query_id": row["query_id"], "question": row["question"],
                        "lexical_ids": [hit["id"] for hit in lexical],
                        "hybrid_ids": [hit["id"] for hit in hybrid],
                        "candidates": list(candidates.values())})
    if not reviews:
        raise ValueError("No questions found")
    fingerprint = hashlib.sha256(json.dumps(reviews, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    for review in reviews:
        review["review_fingerprint"] = fingerprint
    return reviews


def main():
    parser = argparse.ArgumentParser(description="Build an offline review page from a local index")
    parser.add_argument("--index", required=True)
    parser.add_argument("--queries", required=True, help="Private JSONL with query_id and question")
    parser.add_argument("--output", default="outputs/retrieval-review.html")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    try:
        if not 1 <= args.limit <= 40:
            raise ValueError("Choose a limit from 1 to 40")
        output = Path(args.output).resolve()
        private = (Path(__file__).resolve().parent / "outputs").resolve()
        if not output.is_relative_to(private):
            raise ValueError("Save the private review page under outputs/")
        if output.exists():
            raise ValueError("Choose a new output filename to preserve the existing review")
        index = SearchIndex(args.index)
        if not index.manifest["embedding_model"]:
            raise ValueError("A local embedding index is needed for hybrid retrieval")
        reviews = build_reviews(index, read_queries(args.queries), args.limit)
        payload = json.dumps(reviews, ensure_ascii=False).replace("<", "\\u003c")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(PAGE.replace("__DATA__", payload), encoding="utf-8")
        print(f"Saved private review page with {len(reviews)} questions to {output}")
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
