import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ingest import read_sources, chunk_sections
from local_model import embed, model_digest
from catalog import author_scope, has_author
from bible_html import BOOKS
from official_sources import preferred_pages, normalize_ministry_question

STOPWORDS = set("a an and are as at be by can do does for from how i in is it of on or that the this to was what when where which who why with you me my our us tell please explain describe".split())

def retrieval_question(question):
    question = normalize_ministry_question(question)
    # An author's name in a question should not drown out the requested topic
    match = re.match(r"^(?:what|how)\s+(?:does|did|do)\s+.+?\s+(?:say|teach|write|explain)\s+(?:about|on)\s+(.+)", question.strip(), re.I)
    return match.group(1).strip(" ?.!") if match else question.strip()

def related_topics(question):
    if re.search(r"\b(?:find|finding|choose|choosing|seek|seeking|get)\b", question, re.I) and re.search(r"\b(?:wife|husband|mate|spouse)\b", question, re.I):
        return ["finding a mate", "choosing a spouse", "wife", "husband"]
    # Related search topics are background, not a classification of the conduct.
    if re.search(r"\bmasturbat(?:ion|ing|e|es)\b", question, re.I):
        return ["sexual immorality", "fornication", "sexual purity", "self-control"]
    return []

def verse_references(question):
    matches = []
    numbered = {"1": ("I", "First"), "2": ("II", "Second"), "3": ("III", "Third")}
    for code, name in BOOKS.items():
        aliases = [name, code]
        if name[:1] in numbered and name[1:2] == " ":
            aliases.extend(prefix + name[1:] for prefix in numbered[name[0]])
        pattern = r"(?<!\w)(?:" + "|".join(re.escape(alias) for alias in aliases) + r")\.?\s+(\d+):(\d+)\b"
        match = re.search(pattern, question, re.I)
        if match:
            matches.append((match.start(), -len(match.group()), name, int(match[1]), int(match[2]), match.end()))
    if not matches:
        return []
    _, _, name, chapter, verse, end = min(matches)
    last = verse
    range_match = re.match(r"\s*[-–—]\s*(?:(\d+):)?(\d+)\b", question[end:])
    if range_match:
        if range_match[1] and int(range_match[1]) != chapter:
            raise ValueError("Use a verse range within one chapter")
        last = int(range_match[2])
        if last < verse or last - verse >= 20:
            raise ValueError("Choose an ascending verse range of at most 20 verses")
    return [f"{name} {chapter}:{number}" for number in range(verse, last + 1)]

def verse_reference(question):
    references = verse_references(question)
    return references[0] if references else ""

def formatted_excerpt(text, passage):
    normalized = " ".join(text.split())
    offset = normalized.find(" ".join(passage.split()))
    if offset < 0:
        raise ValueError("Passage does not match its stored source")
    start = len(normalized[:offset].split())
    end = start + len(passage.split())
    spans = list(re.finditer(r"\S+", text))
    return text[spans[start].start():spans[end - 1].end()]

def scoped_semantic_similarity(matrix, query, eligible):
    norm = max(np.linalg.norm(query), 1e-12)
    # Narrow scopes avoid scoring unrelated books; broad scopes avoid copying most vectors.
    if len(eligible) * 20 <= len(matrix):
        return (matrix[eligible] @ query) / norm
    return (matrix @ query)[eligible] / norm

def top_semantic_indices(scores, eligible, limit):
    if len(scores) <= limit:
        return eligible[np.argsort(-scores, kind="stable")]
    cutoff = np.partition(scores, len(scores) - limit)[len(scores) - limit]
    candidates = np.flatnonzero(scores >= cutoff)
    order = np.argsort(-scores[candidates], kind="stable")[:limit]
    return eligible[candidates[order]]

def build_index(sources, output, embedding_model=None, progress=None, resume=False):
    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new index path to preserve the previous version")
    sections, files, audit = read_sources(sources)
    chunks = chunk_sections(sections)
    if not chunks:
        raise ValueError("No usable text found")
    model_hash = model_digest(embedding_model) if embedding_model else None
    output.parent.mkdir(parents=True, exist_ok=True)
    pending = output.with_suffix(output.suffix + ".building")
    if pending.exists() and not resume:
        raise ValueError("An unfinished build exists at " + str(pending))
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "files": files,
                "audit": audit, "chunks": len(chunks), "chunk_words": 220, "overlap_words": 40,
                "embedding_model": embedding_model, "embedding_digest": model_hash,
                "embedding_retries": 0, "complete": False,
                "collections": {row["title"]: row.get("kind", "ministry") for row in sections}}
    with closing(sqlite3.connect(pending)) as db, db:
        if db.execute("SELECT name FROM sqlite_master WHERE name='metadata'").fetchone():
            row = db.execute("SELECT value FROM metadata WHERE name='manifest'").fetchone()
            if not resume or not row:
                raise ValueError("This unfinished index has no resumable manifest; choose a new path")
            previous = json.loads(row[0])
            keys = ("files", "chunks", "chunk_words", "overlap_words", "embedding_model", "embedding_digest")
            if previous["complete"] or any(previous[key] != manifest[key] for key in keys):
                raise ValueError("Sources or model settings changed; choose a new index path")
            manifest = previous
        else:
            db.executescript("CREATE TABLE chunks (id TEXT PRIMARY KEY, section_id TEXT, title TEXT, heading TEXT, text TEXT, url TEXT, pages TEXT, vector BLOB);"
                         "CREATE VIRTUAL TABLE passages USING fts5(title, heading, text, content='chunks', content_rowid='rowid');"
                         "CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT);")
            db.execute("INSERT INTO metadata VALUES ('manifest', ?)", (json.dumps(manifest),))
            db.commit()
        db.execute("CREATE TABLE IF NOT EXISTS reference_passages (id TEXT PRIMARY KEY, reference TEXT, kind TEXT, text TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS source_sections (id TEXT PRIMARY KEY, title TEXT, heading TEXT, position INTEGER, text TEXT)")
        db.execute("CREATE INDEX IF NOT EXISTS source_order ON source_sections(title, position)")
        positions = Counter()
        for row in sections:
            positions[row["title"]] += 1
            db.execute("INSERT OR IGNORE INTO source_sections VALUES (?,?,?,?,?)", (row["section_id"], row["title"], row["heading"], positions[row["title"]], row["text"]))
            if row.get("kind") in {"bible", "notes"}:
                db.execute("INSERT OR IGNORE INTO reference_passages VALUES (?,?,?,?)", (row["section_id"], row["heading"], row["kind"], row["text"]))
        completed = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
        if completed and db.execute("SELECT id FROM chunks ORDER BY rowid DESC LIMIT 1").fetchone()[0] != chunks[completed - 1]["id"]:
            raise ValueError("Unfinished index does not match the source ordering")
        for start in range(completed, len(chunks), 32):
            batch = chunks[start:start + 32]
            vectors = [None] * len(batch)
            if embedding_model:
                inputs = [row["title"] + "\n" + row["heading"] + "\n" + row["text"] for row in batch]
                for attempt in range(3):
                    try:
                        vectors = embed(inputs, embedding_model)
                        break
                    except RuntimeError:
                        if attempt == 2:
                            raise
                        manifest["embedding_retries"] += 1
                        time.sleep(0.5 * (attempt + 1))
            if len(vectors) != len(batch):
                raise ValueError("Embedding count does not match the batch")
            for row, vector in zip(batch, vectors):
                blob = None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()
                db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)", (row["id"], row["section_id"], row["title"], row["heading"], row["text"], row["url"], json.dumps(row["pages"]), blob))
            if (start + len(batch)) % 1024 == 0 or start + len(batch) == len(chunks):
                db.execute("UPDATE metadata SET value=? WHERE name='manifest'", (json.dumps(manifest),))
                db.commit()
            if progress:
                progress(min(start + len(batch), len(chunks)), len(chunks))
        db.execute("INSERT INTO passages(passages) VALUES ('rebuild')")
        manifest["complete"] = True
        db.execute("UPDATE metadata SET value=? WHERE name='manifest'", (json.dumps(manifest),))
    pending.rename(output)
    return {key: manifest[key] for key in ("audit", "chunks", "embedding_model", "complete")}

def extend_index(base, sources, output):
    base, output = Path(base).resolve(), Path(output).resolve()
    pending = output.with_suffix(output.suffix + ".building")
    if output.exists() or pending.exists():
        raise ValueError("Choose a new index path to preserve existing versions")
    sections, files, audit = read_sources(sources)
    chunks = chunk_sections(sections)
    if not chunks:
        raise ValueError("No usable new text found")
    with closing(sqlite3.connect(base.as_uri() + "?mode=ro", uri=True)) as original:
        row = original.execute("SELECT value FROM metadata WHERE name='manifest'").fetchone()
        if not row:
            raise ValueError("Base index has no manifest")
        manifest = json.loads(row[0])
        if not manifest.get("complete"):
            raise ValueError("Base index is incomplete")
        old_paths = {row["path"] for row in manifest["files"]}
        new_paths = [row["path"] for row in files]
        if len(new_paths) != len(set(new_paths)) or any(path in old_paths for path in new_paths):
            raise ValueError("New sources repeat a file or include one already in the base index")
        old_titles = set(manifest.get("collections", {}))
        if any(row["title"] in old_titles for row in sections):
            raise ValueError("New sources reuse a title label; rebuild to revise an existing title")
        model = manifest["embedding_model"]
        if model and model_digest(model) != manifest["embedding_digest"]:
            raise ValueError("Local embedding model differs from the base index")
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            with closing(sqlite3.connect(pending)) as db, db:
                original.backup(db)
                positions = Counter(dict(db.execute(
                    "SELECT title, MAX(position) FROM source_sections GROUP BY title")))
                for section in sections:
                    if db.execute("SELECT 1 FROM source_sections WHERE id=?", (section["section_id"],)).fetchone():
                        raise ValueError("A new section already exists in the base index")
                    positions[section["title"]] += 1
                    db.execute("INSERT INTO source_sections VALUES (?,?,?,?,?)",
                               (section["section_id"], section["title"], section["heading"],
                                positions[section["title"]], section["text"]))
                    if section.get("kind") in {"bible", "notes"}:
                        db.execute("INSERT INTO reference_passages VALUES (?,?,?,?)",
                                   (section["section_id"], section["heading"], section["kind"], section["text"]))
                for start in range(0, len(chunks), 32):
                    batch = chunks[start:start + 32]
                    vectors = [None] * len(batch)
                    if model:
                        inputs = [row["title"] + "\n" + row["heading"] + "\n" + row["text"] for row in batch]
                        for attempt in range(3):
                            try:
                                vectors = embed(inputs, model)
                                break
                            except RuntimeError:
                                if attempt == 2:
                                    raise
                                manifest["embedding_retries"] += 1
                                time.sleep(0.5 * (attempt + 1))
                    if len(vectors) != len(batch):
                        raise ValueError("Embedding count does not match the batch")
                    for row, vector in zip(batch, vectors):
                        blob = None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()
                        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)",
                                   (row["id"], row["section_id"], row["title"], row["heading"],
                                    row["text"], row["url"], json.dumps(row["pages"]), blob))
                db.execute("INSERT INTO passages(passages) VALUES ('rebuild')")
                manifest["files"].extend(files)
                manifest["audit"] = dict(Counter(manifest["audit"]) + Counter(audit))
                manifest["chunks"] += len(chunks)
                manifest["collections"].update({row["title"]: row.get("kind", "ministry") for row in sections})
                manifest["refreshed_at"] = datetime.now(timezone.utc).isoformat()
                db.execute("UPDATE metadata SET value=? WHERE name='manifest'", (json.dumps(manifest),))
            pending.rename(output)
        except Exception:
            pending.unlink(missing_ok=True)
            raise
    return {"added_files": len(files), "added_sections": len(sections),
            "added_chunks": len(chunks), "total_chunks": manifest["chunks"],
            "embedding_model": model}

class SearchIndex:
    def __init__(self, path):
        self.path = Path(path).resolve()
        with closing(self.connect()) as db:
            self.manifest = json.loads(db.execute("SELECT value FROM metadata WHERE name='manifest'").fetchone()[0])
        if not self.manifest["complete"]:
            raise ValueError("Index is incomplete")
        self.authors = self.manifest.get("authors", {})
        self.collections = self.manifest.get("collections", {})
        self.vector_rows = []
        self.vector_positions = {}
        self.all_vector_positions = np.empty(0, dtype=np.int32)
        self.matrix = None
        if self.manifest["embedding_model"]:
            with closing(self.connect()) as db:
                self.vector_rows = db.execute("SELECT rowid, title, vector FROM chunks").fetchall()
            self.matrix = np.stack([np.frombuffer(row[2], dtype=np.float32) for row in self.vector_rows])
            self.matrix /= np.maximum(np.linalg.norm(self.matrix, axis=1, keepdims=True), 1e-12)
            self.vector_rows = [(row[0], row[1]) for row in self.vector_rows]
            positions = defaultdict(list)
            for position, (_, title) in enumerate(self.vector_rows):
                positions[title].append(position)
            self.vector_positions = {title: np.asarray(items, dtype=np.int32)
                                     for title, items in positions.items()}
            self.all_vector_positions = np.arange(len(self.vector_rows), dtype=np.int32)

    def connect(self):
        return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)

    def titles(self):
        with closing(self.connect()) as db:
            return [row[0] for row in db.execute("SELECT DISTINCT title FROM chunks ORDER BY title")]

    def eligible_vectors(self, titles):
        if titles == self.vector_positions.keys():
            return self.all_vector_positions
        groups = [self.vector_positions[title] for title in titles
                  if title in self.vector_positions]
        return (np.sort(np.concatenate(groups)) if groups
                else np.empty(0, dtype=np.int32))

    def result(self, row, score, terms, ranks):
        row.update(score=round(score, 6), pages=json.loads(row["pages"]),
                   author=self.authors.get(row["title"], {}).get("author", "Unverified"),
                   kind=self.collections.get(row["title"], "ministry"))
        searchable = " ".join(row[key] for key in ["title", "heading", "text"])
        row["matched_terms"] = [term for term in terms if re.search(r"\b" + re.escape(term) + r"\b", searchable, re.I)]
        row["retrieval_ranks"] = ranks
        page = self.manifest.get("website_pages", {}).get(row["title"])
        if page:
            row["web_reference"] = True
            row["publisher"] = page["publisher"]
            row["fetched_at"] = page["fetched_at"]
        if row["kind"] == "songs":
            row.update(self.manifest.get("songs", {}).get(row["title"], {}))
            with closing(self.connect()) as db:
                section = db.execute('SELECT text FROM source_sections WHERE id=?', (row['section_id'],)).fetchone()
            if section:
                row['text'] = formatted_excerpt(section[0], row['text'])
        if row["kind"] in {"bible", "notes"}:
            row["url"] = "/api/reference/" + row["section_id"]
        return row

    def context(self, chunk_id, words=300):
        if not 300 <= words <= 8100:
            raise ValueError("Choose 300 to 8,100 words of context on each side")
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            chunk = db.execute("SELECT section_id, text FROM chunks WHERE id=?", (chunk_id,)).fetchone()
            if not chunk:
                raise ValueError("Passage not found")
            if not db.execute("SELECT name FROM sqlite_master WHERE name='source_sections'").fetchone():
                raise ValueError("Rebuild this older index to enable expanded context")
            section = db.execute("SELECT * FROM source_sections WHERE id=?", (chunk["section_id"],)).fetchone()
            if not section:
                raise ValueError("Source section unavailable")
            normalized = " ".join(section["text"].split())
            start = normalized.find(" ".join(chunk["text"].split()))
            if start < 0:
                raise ValueError("Passage does not match its stored source")
            start = len(normalized[:start].split())
            end = start + len(chunk["text"].split())
            text = section["text"].split()
            left, right = max(0, start - words), min(len(text), end + words)
            spans = list(re.finditer(r"\S+", section["text"]))
            excerpt = section["text"][spans[left].start():spans[right - 1].end()]
            blocks = [{"heading": section["heading"], "text": excerpt}]
            more = left > 0 or right < len(text)
            for before, remaining in [(True, words - (start - left)), (False, words - (right - end))]:
                operator, direction = ("<", "DESC") if before else (">", "ASC")
                rows = db.execute(f"SELECT heading, text FROM source_sections WHERE title=? AND position {operator} ? ORDER BY position {direction}", (section["title"], section["position"]))
                for row in rows:
                    if remaining <= 0:
                        more = True
                        break
                    neighbor = row["text"].split()
                    excerpt = neighbor[-remaining:] if before else neighbor[:remaining]
                    block = {"heading": row["heading"], "text": " ".join(excerpt)}
                    blocks.insert(0, block) if before else blocks.append(block)
                    remaining -= len(excerpt)
                    if len(excerpt) < len(neighbor):
                        more = True
            return {"title": section["title"], "sections": blocks, "more": more, "words_each_side": words}

    def search(self, question, mode="lexical", limit=5, book="", author="auto", collection="all", preferred_topics=None):
        return self._search(question, mode, limit, book, author, collection, preferred_topics)

    def _search(self, question, mode, limit, book, author, collection, preferred_topics, query_cache=None):
        if not question.strip() or len(question) > 2000 or not 1 <= limit <= 100:
            raise ValueError("Enter a question up to 2,000 characters and a limit from 1 to 100")
        if mode not in {"lexical", "hybrid"}:
            raise ValueError("Search mode must be lexical or hybrid")
        scope = author_scope(question, author)
        if scope not in {"all", "Witness Lee", "Watchman Nee"}:
            raise ValueError("Choose all authors, Witness Lee or Watchman Nee")
        if collection not in {"all", "ministry", "bible", "notes", "balanced", "songs"}:
            raise ValueError("Choose a supported collection")
        if collection == "balanced":
            if limit < 3:
                raise ValueError("Choose at least three passages for balanced sources")
            query_cache = {}
            groups = {kind: self._search(question, mode, limit, book if kind == "ministry" else "",
                                        author if kind == "ministry" else "all", kind, preferred_topics,
                                        query_cache)
                      for kind in ["ministry", "bible", "notes"]}
            selected = []
            # Two ministry slots for each Bible + footnote pair
            order = ["ministry", "bible", "notes"] if limit == 3 else ["ministry", "bible", "ministry", "notes"]
            while len(selected) < limit and any(groups.values()):
                for kind in order:
                    if groups[kind]:
                        selected.append(groups[kind].pop(0))
                    if len(selected) == limit:
                        break
            return selected
        titles = [title for title in self.titles() if book.casefold() in title.casefold()
                  and (scope == "all" or has_author(self.authors.get(title, {}).get("author", ""), scope))
                  and (collection == "all" or self.collections.get(title, "ministry") == collection)]
        if not titles:
            return []
        eligible_titles = set(titles)
        focused = retrieval_question(question)
        topics = related_topics(question)
        if topics:
            focused += " " + " ".join(topics)
        references = verse_references(question)
        reference = references[0] if references else ""
        terms = [word for word in re.findall(r"\w+", focused.casefold()) if word not in STOPWORDS]
        scores = Counter()
        ranks = {}
        candidates = max(100, limit * 4)
        direct = []
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            song_number = re.search(r"\b(hymns?|hymnal|songbase(?: song)?|blue songbook)\s*#?\s*(\d+)\b", question, re.I)
            if song_number and db.execute("SELECT name FROM sqlite_master WHERE name='song_catalog'").fetchone():
                label, number = song_number.groups()
                if label.casefold().startswith('songbase'):
                    song_rows = db.execute('SELECT DISTINCT section_id,title FROM song_catalog WHERE song_id=?', (number,)).fetchall()
                    # Songs without a songbook number still have a Songbase ID.
                    song_rows = [*song_rows, *db.execute('SELECT id AS section_id,title FROM source_sections WHERE id=?', ('songbase-' + number,)).fetchall()]
                else:
                    name = 'Blue Songbook' if label.casefold() == 'blue songbook' else 'Hymnal'
                    song_rows = db.execute('SELECT section_id,title FROM song_catalog WHERE number=? AND book=?', (number, name)).fetchall()
                direct = [row for song in song_rows if song['title'] in eligible_titles
                          for row in db.execute('SELECT rowid FROM chunks WHERE section_id=? ORDER BY rowid LIMIT 1', (song['section_id'],))]
                if not direct:
                    return []
                for rank, row in enumerate(direct, 1):
                    scores[row[0]] += 1 / rank
                    ranks.setdefault(row[0], {})['song'] = rank
            if reference:
                placeholders = ",".join("?" for title in titles)
                for item in references:
                    rows = db.execute("SELECT rowid FROM chunks WHERE title IN (" + placeholders + ") AND (heading=? OR heading LIKE ?) ORDER BY length(heading), rowid LIMIT ?", [*titles, item, item + " footnote %", candidates - len(direct)]).fetchall()
                    direct.extend(rows)
                    if len(direct) == candidates:
                        break
                for rank, row in enumerate(direct, 1):
                    scores[row[0]] += 1 / rank
                    ranks.setdefault(row[0], {})["reference"] = rank
            if terms:
                expression = " OR ".join('"' + word + '"' for word in dict.fromkeys(terms))
                placeholders = ",".join("?" for title in titles)
                lexical = db.execute("SELECT c.rowid FROM passages JOIN chunks c ON c.rowid=passages.rowid WHERE passages MATCH ? AND c.title IN (" + placeholders + ") ORDER BY bm25(passages, 2, 1.5, 1) LIMIT ?", [expression, *titles, candidates]).fetchall()
                for rank, row in enumerate(lexical, 1):
                    scores[row[0]] += 1 / (60 + rank)
                    ranks.setdefault(row[0], {})["words"] = rank
            if mode == "hybrid":
                model = self.manifest["embedding_model"]
                if not model:
                    raise ValueError("Build an index with an embedding model for hybrid search")
                if query_cache is None:
                    query_cache = {}
                if not query_cache.get("model_verified"):
                    if model_digest(model) != self.manifest["embedding_digest"]:
                        raise ValueError("Embedding model changed; rebuild the index")
                    query_cache["model_verified"] = True
                vectors = query_cache.setdefault("vectors", {})
                if focused not in vectors:
                    vectors[focused] = np.asarray(embed([focused], model, query=True)[0], dtype=np.float32)
                query = vectors[focused]
                eligible = self.eligible_vectors(eligible_titles)
                similarity = scoped_semantic_similarity(self.matrix, query, eligible)
                for rank, index in enumerate(top_semantic_indices(similarity, eligible, candidates), 1):
                    scores[self.vector_rows[index][0]] += (3 if collection == 'songs' else 1) / (60 + rank)
                    ranks.setdefault(self.vector_rows[index][0], {})["meaning"] = rank
            hits = []
            seen = set()
            title_counts = Counter()
            ranked = scores.most_common()
            website_titles = set(self.manifest.get("website_pages", {}))
            preferred = preferred_pages(question, preferred_topics)
            if website_titles and preferred and terms and not reference:
                # Promote relevant reviewed pages, never bypass an author or collection filter.
                website_candidates = db.execute("SELECT c.rowid,c.title,c.url FROM passages JOIN chunks c ON c.rowid=passages.rowid WHERE passages MATCH ? AND c.title IN (" + ",".join("?" for _ in website_titles) + ") ORDER BY bm25(passages,2,1.5,1) LIMIT ?",
                                                (expression, *website_titles, 100)).fetchall()
                website_candidates.sort(key=lambda row: preferred.index(row[2]) if row[2] in preferred else len(preferred))
                promoted = []
                promoted_titles = set()
                for row in website_candidates:
                    if row[2] in preferred and row[1] in eligible_titles and row[1] not in promoted_titles:
                        scores[row[0]] = max(scores[row[0]], 1 / 60)
                        ranks.setdefault(row[0], {})["website"] = len(promoted) + 1
                        promoted.append(row[0])
                        promoted_titles.add(row[1])
                        if len(promoted) == min(3, limit):
                            break
                ranked = [(rowid, scores[rowid]) for rowid in promoted] + [(rowid, score) for rowid, score in ranked if rowid not in promoted]
            # Prefer varied books, then fill the requested count from other sections
            deferred = []
            for rowid, score in ranked:
                if direct and rowid not in {row[0] for row in direct}:
                    continue
                row = dict(db.execute("SELECT id, section_id, title, heading, text, url, pages FROM chunks WHERE rowid=?", (rowid,)).fetchone())
                if row["section_id"] in seen:
                    continue
                if not book and not reference and limit >= 6 and title_counts[row["title"]] >= 2:
                    deferred.append((rowid, score))
                    continue
                seen.add(row["section_id"])
                title_counts[row["title"]] += 1
                hits.append(self.result(row, score, terms, ranks[rowid]))
                if len(hits) == limit:
                    break
            if len(hits) < limit and deferred:
                for rowid, score in deferred:
                    row = dict(db.execute("SELECT id, section_id, title, heading, text, url, pages FROM chunks WHERE rowid=?", (rowid,)).fetchone())
                    if row["section_id"] in seen:
                        continue
                    seen.add(row["section_id"])
                    hits.append(self.result(row, score, terms, ranks[rowid]))
                    if len(hits) == limit:
                        break
        return hits
