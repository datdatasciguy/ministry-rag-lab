"""Build a private offline page for checking locally generated answers against sources."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from review_retrieval import read_queries


PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local answer support review</title>
<style>
body { max-width: 1000px; margin: 32px auto; padding: 0 18px; color: #1a2830; background: #f7f7f2; font: 16px/1.5 system-ui, sans-serif; }
header, .controls, .grades { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
header { justify-content: space-between; }
button { cursor: pointer; padding: 7px 11px; border: 1px solid #8a9ba1; border-radius: 5px; background: white; font: inherit; }
button:focus-visible { outline: 3px solid #246f8d; }
.card { margin: 16px 0; padding: 16px; border: 1px solid #c7d1cf; border-radius: 8px; background: white; }
.card h3 { margin: 0 0 5px; }
.meta { color: #4d6067; font-size: 14px; }
.body { white-space: pre-wrap; overflow-wrap: anywhere; }
.grades button[aria-pressed="true"] { background: #175b70; color: white; border-color: #175b70; }
.source-links { display: flex; flex-wrap: wrap; gap: 10px; }
.card:target { outline: 3px solid #246f8d; }
#notice { min-height: 24px; color: #335d5a; }
</style>
<script id="reviews" type="application/json">__DATA__</script>
<header>
  <h1>Local answer support review</h1>
  <div class="controls">
    <button id="previous">Previous</button><button id="next">Next</button>
    <button id="unfinished">Next unfinished</button>
    <label for="restore">Open saved ratings JSONL</label><input id="restore" type="file" accept=".jsonl,application/jsonl">
    <button id="save">Save ratings JSONL</button>
  </div>
</header>
<p>Read the answer and its retrieved evidence. Check each substantive claim and citation. An abstention can be appropriate when this evidence does not answer the question.</p>
<p>For an answer: <strong>0</strong> unsupported · <strong>1</strong> mixed or incomplete · <strong>2</strong> supported. For an abstention: <strong>0</strong> unwarranted · <strong>3</strong> appropriate.</p>
<p id="progress"></p><h2 id="question"></h2><p id="notice" role="status"></p>
<main><section id="answer-card" class="card"><h3>Answer</h3><p id="answer" class="body"></p><p id="answer-meta" class="meta"></p><nav id="source-links" class="source-links" aria-label="Cited sources"></nav><div id="grades" class="grades"></div></section><section id="sources"></section></main>
<script>
const reviews = JSON.parse(document.getElementById('reviews').textContent);
const grades = reviews.map(() => null);
let position = 0;
const el = (tag, text, className) => {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
};

function updateProgress() {
  const rated = grades.filter(grade => grade !== null).length;
  document.getElementById('progress').textContent = `Question ${position + 1} of ${reviews.length} · ${rated} of ${reviews.length} rated`;
}

function render() {
  const review = reviews[position];
  updateProgress();
  document.getElementById('question').textContent = review.question;
  document.getElementById('answer').textContent = review.answer;
  document.getElementById('answer-meta').textContent =
    `Model: ${review.model || 'local default'} · claimed support: ${review.support_level} · abstained: ${review.abstain} · cited sources: ${review.citations.join(', ') || 'none'}`;
  const links = document.getElementById('source-links');
  links.replaceChildren();
  for (const number of new Set(review.citations)) {
    const link = el('a', `Cited source [${number}]`);
    link.href = `#source-${position}-${number}`;
    links.append(link);
  }
  document.getElementById('previous').disabled = position === 0;
  document.getElementById('next').disabled = position === reviews.length - 1;
  const choices = document.getElementById('grades');
  choices.replaceChildren(el('span', 'Human judgment: '));
  for (const grade of review.abstain ? [0, 3] : [0, 1, 2]) {
    const button = el('button', String(grade));
    button.type = 'button';
    button.setAttribute('aria-label', `Rate answer support ${grade}`);
    button.setAttribute('aria-pressed', String(grades[position] === grade));
    button.addEventListener('click', () => {
      grades[position] = grade;
      for (const choice of choices.querySelectorAll('button')) {
        choice.setAttribute('aria-pressed', String(choice === button));
      }
      updateProgress();
    });
    choices.append(button);
  }
  const list = document.getElementById('sources');
  list.replaceChildren();
  review.sources.forEach((source, index) => {
    const card = el('article', '', 'card');
    card.id = `source-${position}-${index + 1}`;
    card.append(el('h3', `[${index + 1}] ${source.title}${source.heading ? ' · ' + source.heading : ''}`));
    card.append(el('p', `${source.kind} · ${source.author} · ${review.citations.includes(index + 1) ? 'cited' : 'retrieved'}`, 'meta'));
    card.append(el('p', source.text, 'body'));
    const back = el('a', 'Back to answer');
    back.href = '#answer-card';
    card.append(back);
    list.append(card);
  });
}

document.getElementById('previous').addEventListener('click', () => { position--; render(); });
document.getElementById('next').addEventListener('click', () => { position++; render(); });
document.getElementById('unfinished').addEventListener('click', () => {
  for (let offset = 1; offset <= reviews.length; offset++) {
    const next = (position + offset) % reviews.length;
    if (grades[next] === null) {
      position = next;
      render();
      return;
    }
  }
  document.getElementById('notice').textContent = 'All answers have a rating.';
});
document.getElementById('restore').addEventListener('change', async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 1_000_000) throw new Error('Ratings file is too large.');
    const rows = (await file.text()).split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line));
    if (rows.length !== reviews.length) throw new Error('Question count differs from this review page.');
    const restored = rows.map((row, index) => {
      const allowed = reviews[index].abstain ? [0, 3] : [0, 1, 2];
      if (row.query_id !== reviews[index].query_id || row.review_fingerprint !== reviews[index].review_fingerprint ||
          (row.abstain !== undefined && row.abstain !== reviews[index].abstain) ||
          (row.support_grade !== null && !allowed.includes(row.support_grade))) {
        throw new Error('Ratings do not match this review page.');
      }
      return row.support_grade;
    });
    restored.forEach((grade, index) => { grades[index] = grade; });
    position = restored.findIndex(grade => grade === null);
    if (position < 0) position = 0;
    render();
    document.getElementById('notice').textContent = 'Ratings restored.';
  } catch (error) {
    document.getElementById('notice').textContent = 'Could not restore ratings: ' + error.message;
  }
  event.target.value = '';
});
document.getElementById('save').addEventListener('click', () => {
  const lines = reviews.map((review, index) => JSON.stringify({
    query_id: review.query_id, review_fingerprint: review.review_fingerprint,
    abstain: review.abstain,
    support_grade: grades[index]
  })).join('\n') + '\n';
  const url = URL.createObjectURL(new Blob([lines], {type: 'application/jsonl'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'answer-support-ratings.jsonl';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  document.getElementById('notice').textContent = 'Saved ratings without questions or passages. Keep the download private.';
});
render();
</script>
</html>
"""


def local_answer(row, port, model, answer_sources):
    body = {"question": row["question"], "answer": True, "mode": "hybrid",
            "book": row.get("book", ""), "author": row.get("author", "auto"),
            "collection": row.get("collection", "all"), "answer_sources": answer_sources,
            "limit": 10, "model": model, "expand_related_topics": False}
    request = Request(f"http://127.0.0.1:{port}/api/query", data=json.dumps(body).encode("utf-8"),
                      headers={"Content-Type": "application/json"}, method="POST")
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=600) as response:
            result = json.load(response)
    except (HTTPError, URLError) as error:
        raise ValueError("The local app could not answer a question. Start it and check its local model.") from error
    if (not isinstance(result, dict) or not isinstance(result.get("answer"), str) or
            type(result.get("abstain")) is not bool):
        raise ValueError("The local app returned an invalid answer")
    sources = result.get("sources")
    citations = result.get("citations")
    if not isinstance(sources, list) or len(sources) > 40 or any(
        not isinstance(source, dict) or not isinstance(source.get("text"), str) for source in sources
    ) or not isinstance(citations, list) or any(
        type(number) is not int or not 1 <= number <= len(sources) for number in citations
    ):
        raise ValueError("The local app returned invalid source references")
    return {"query_id": row["query_id"], "question": row["question"],
            "answer": result["answer"], "model": result.get("model", model),
            "support_level": result.get("support_level", "unknown"),
            "abstain": result.get("abstain", False), "citations": citations,
            "sources": [{"title": source.get("title", "Untitled"),
                         "heading": source.get("heading", ""),
                         "kind": source.get("kind", "source"),
                         "author": source.get("author", "Unverified"),
                         "text": source["text"]} for source in sources]}


def build_reviews(queries, port, model, answer_sources, capture=None):
    queries = list(queries)
    if not queries:
        raise ValueError("No questions found")
    request_fingerprint = hashlib.sha256(json.dumps(
        {"queries": queries, "port": port, "model": model, "answer_sources": answer_sources},
        sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    reviews = []
    if capture and capture.exists():
        for number, line in enumerate(capture.read_text(encoding="utf-8").splitlines(), 1):
            if number > len(queries):
                raise ValueError("Saved capture has more answers than the question file")
            record = json.loads(line)
            review = record.get("review") if isinstance(record, dict) else None
            if (not isinstance(record, dict) or record.get("request_fingerprint") != request_fingerprint or
                    not isinstance(review, dict) or review.get("query_id") != queries[number - 1]["query_id"] or
                    review.get("question") != queries[number - 1]["question"] or
                    not isinstance(review.get("answer"), str) or not isinstance(review.get("sources"), list) or
                    any(not isinstance(source, dict) or not isinstance(source.get("text"), str)
                        for source in review["sources"])):
                raise ValueError("Saved capture does not match these questions and answer settings")
            reviews.append(review)
    for row in queries[len(reviews):]:
        review = local_answer(row, port, model, answer_sources)
        known_models = {item["model"] for item in reviews if item.get("model")}
        if known_models and review["model"] and review["model"] not in known_models:
            raise ValueError("The local answer model changed during this capture")
        reviews.append(review)
        if capture:
            records = [{"request_fingerprint": request_fingerprint, "review": review} for review in reviews]
            pending = capture.with_name(capture.name + ".pending")
            pending.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
                               encoding="utf-8")
            pending.replace(capture)
        print(f"Captured {len(reviews)} of {len(queries)} local answers")
    fingerprint = hashlib.sha256(json.dumps(reviews, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    for review in reviews:
        review["review_fingerprint"] = fingerprint
    return reviews


def main():
    parser = argparse.ArgumentParser(description="Build a private support review page from the running local app")
    parser.add_argument("--queries", required=True, help="Private JSONL with query_id and question")
    parser.add_argument("--output", required=True, help="Private HTML under outputs/")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--model", default="", help="Installed local answer model, or the app's saved default")
    parser.add_argument("--answer-sources", type=int, default=8)
    parser.add_argument("--capture", help="Ignored JSONL checkpoint under outputs/; defaults beside the HTML")
    args = parser.parse_args()
    try:
        if not 1 <= args.port <= 65535 or not 1 <= args.answer_sources <= 40:
            raise ValueError("Choose a valid local port and 1–40 answer sources")
        output = Path(args.output).resolve()
        private = (Path(__file__).resolve().parent / "outputs").resolve()
        if not output.is_relative_to(private):
            raise ValueError("Save the private review page under outputs/")
        if output.exists():
            raise ValueError("Choose a new output filename to preserve the existing review")
        capture = Path(args.capture).resolve() if args.capture else output.with_suffix(".captures.jsonl")
        if not capture.is_relative_to(private) or capture == output:
            raise ValueError("Save the private capture under outputs/ with a separate filename")
        capture.parent.mkdir(parents=True, exist_ok=True)
        reviews = build_reviews(read_queries(args.queries), args.port, args.model, args.answer_sources, capture)
        payload = json.dumps(reviews, ensure_ascii=False).replace("<", "\\u003c")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(PAGE.replace("__DATA__", payload), encoding="utf-8")
        print(f"Saved private support review page with {len(reviews)} questions to {output}")
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
