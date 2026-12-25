# Ministry Search RAG

A local reading assistant for a collection you supply. Search passages across
books, Bible verses, footnotes and songs, then ask a local model to answer with
numbered sources you can open and read. The collection stays on your computer;
this repo contains the app and setup notes.

## Desktop download

For setup without Python or terminal commands, use the
[desktop installer previews](https://github.com/datdatasciguy/ministry-rag-lab/releases).
Windows x64 and Mac Apple Silicon/Intel packages bundle the app runtime.
You still supply a private collection index and install the local model runtime.
See [desktop setup](docs/desktop_install.md) for the first-run steps and preview
limitations.

## Reading controls

Quick, Standard and Detailed presets set the answer length and source count to fit your selected model. Keep Collection visible to choose ministry, Bible, footnotes or balanced evidence. Open Advanced for book and author filters, model selection, search mode and exact limits. Changing a numeric limit marks the preset as Custom.

Answers render headings, lists, emphasis and inline passage citations. Click a reference such as [14] to jump to its numbered source card, then expand context for more surrounding text. Model text is rendered as text and safe formatting, never executable HTML.

Answers require direct support for the actual question. Related themes alone do not establish a spiritual meaning. When the retrieved passages lack that support, the model should say so and ask for clarification; this does not prove the whole corpus lacks an answer. Advanced includes an optional extrapolation switch, off by default. Any speculation appears in a separate labeled box with no direct-evidence citations or attribution to the ministry.

Validation checks citation bounds, quotation text, unsupported-answer citations and explicit admissions of missing direct support. These checks do not prove that every claim follows from its passage; model errors remain possible. The local check for the reported ambiguous term and a supported life question is a focused check, not a general accuracy benchmark.

If a draft admits missing direct evidence but still offers a cited answer, strict mode rejects it. With separate extrapolation enabled, you can inspect that draft in the warning box instead. Citation markers are removed, supporting citations are empty, and the retrieved source cards remain available for comparison. This does not validate the draft as ministry teaching.

Answers distinguish direct support, related background teachings and no useful evidence. Related teachings can have citations for their broader principles while acknowledging they do not establish the specific conclusion. Any application beyond those principles belongs in the separate opt-in extrapolation section. If the draft mixes them, the app tries one separation pass and otherwise shows the rejected draft only as unverified extrapolation.

Searches mentioning masturbation also retrieve the background topics sexual immorality, fornication, sexual purity and self-control. The UI reports these extra topics. This is a limited, explicit query expansion, not a declaration that the conduct belongs to any particular category. Existing collection, book and author filters still apply.

## Research and related searches

For questions that need a wider view, open **Deep research** below the search controls. It reads the selected collection in saved batches, collects verified excerpts, then combines small summaries into a final cited report. You can pause, resume and summarize the findings so far. Start with a short time or batch budget; a full collection run can take hours or days. See [how Deep research works](docs/deep_research.md).

Finding a wife, husband, mate or spouse searches related wording together, so a different term in a book does not hide a useful passage. These extra terms broaden retrieval; the answer still needs evidence.

Introductory questions use the same RAG as other questions. The local model identifies relevant topics so matching FAQ, biography, statement-of-faith and introductory website passages receive priority within your filters. Answers explain the ministry directly and cite the retrieved sources. They are generated from evidence rather than fixed question/answer templates.

[Reviewed website references](docs/website_sources.md) can be added to a new local index. Relevant LSM, DCP, A Faithful Word and localchurches.org pages receive a limited retrieval preference, with targeted introductions and FAQs prioritized for common questions. Website publisher labels distinguish these from individual authors' books. Downloaded text stays local.

## Run from source

Use Python 3.11+ and [Ollama](https://ollama.com/) for model features.

```bash
python -m pip install -r requirements.txt
python rag.py build --source /path/to/your/book-export --index data/books.sqlite
python rag.py search "Your question" --index data/books.sqlite
python app.py --index data/books.sqlite
```

For local retrieval comparisons, add `--ids-only` to `rag.py search`. It prints
ranked passage IDs and actual source-kind counts, without passage text or the
question. Keep the output local: IDs still refer to your private index. This
does not score relevance or answer support on its own.

To compare lexical and hybrid ranking on the same local query and filters, use
`python rag.py compare "Your question" --index data/books.sqlite --limit 10`.
The JSON keeps each ranked ID list, its source mix, and the number of IDs shared
at that limit. It omits passage text and the question, but IDs still belong to
your private index. Overlap is not a relevance score; review the actual
passages and support labels privately before judging either mode.

For a real-collection review, make a private JSONL file with one line per
question, for example `{"query_id":"q1","question":"..."}`. Optional
`book`, `author`, and `collection` fields use the same filters as `rag.py`.
Build an offline review page from your local index:

```bash
python review_retrieval.py --index data/books.sqlite --queries outputs/questions.jsonl --output outputs/review-1.html --limit 10
```

Open the HTML locally. It shows each distinct passage once with its lexical
and hybrid ranks. Grade its relevance 0–3, then save the ratings JSONL from
the page. The progress line shows ratings for the current question and the
whole review. **Next unfinished** skips to another question needing ratings;
**Show unrated passages only** hides completed cards while you work, and you
can turn it off to revisit a grade. Selecting a grade keeps your place on the
page. The saved file has IDs and grades but no question or passage text.
Both the page and ratings are private; keep them under `outputs/`. Save before
closing, then use **Open saved ratings JSONL** to resume later. The page checks
a fingerprint of its questions and displayed passages before loading grades,
so ratings from a changed index or review set cannot silently attach to new
text. A rebuilt review with different results needs fresh ratings.

After reviewing both ranked lists against the local collection, put one
question per line in an ignored JSONL file. Each line needs a private
`query_id`, the `lexical_ids` and `hybrid_ids` from `rag.py compare`, and a
`relevance` object mapping reviewed passage IDs (as strings) to grades 0–3.
Use 0 for irrelevant, 1 for partly useful, 2 for relevant, and 3 for directly
supporting the question. Rate every distinct passage returned by either method,
including results past the chosen cutoff. The scorer skips a question until its
whole reviewed candidate pool is rated, so the ideal ranking has complete
grades. Then run:

```bash
python evaluate_retrieval.py outputs/reviewed-rankings.jsonl --limit 10
```

The scorer reports paired mean precision, nDCG, and reciprocal rank at the
cutoff, plus the number of pairs skipped for missing judgments. Ratings for IDs
outside the ranked candidates are rejected. The scorer prints no
questions, passages, or IDs. Scores use the reviewed candidate pool as their
reference, not every relevant passage in the corpus; incomplete judgments and
small question sets limit what the numbers mean. Keep review files and results
local. Answer-support review is a separate step. With the local app and its
chosen answer model running, make an offline page from the same private question
file:

```bash
python review_answer_support.py --queries outputs/questions.jsonl --output outputs/answer-review-1.html --answer-sources 8
```

The script sends each question only to the app on `127.0.0.1:8000` and saves
answers and retrieved passages inside the ignored HTML file. Read each answer
against all displayed passages and check its citations. Answered questions offer
unsupported, mixed, or supported grades; abstentions offer unwarranted or
appropriate grades. Cited source links jump to the matching passage, with a
link back to the answer. Save ratings JSONL from the page;
it contains IDs, a review fingerprint, answered/abstained status, and grades,
without answer or passage text.
Open that file in the page to resume. This creates a human review workflow, not
an automatic answer-quality score. The script also keeps an ignored
`.captures.jsonl` checkpoint beside the HTML. If a local answer fails, rerun
the same command to resume without regenerating completed answers. The checkpoint
contains private questions, answers and passages; keep it, the page and ratings
local. Choose a new HTML filename for a new review so the existing one is preserved.

After rating, summarize one or more exported JSONL files locally:

```bash
python evaluate_answer_support.py outputs/answer-support-ratings.jsonl
python evaluate_answer_support.py outputs/first-ratings.jsonl outputs/remaining-ratings.jsonl
```

The command counts unsupported, mixed, and supported answers separately from
unwarranted and appropriate abstentions, and shows how many remain unrated. It
prints no questions, passages, or IDs. Keep each review batch in its own file;
the scorer combines distinct questions and rejects duplicate IDs across files.
These counts describe only the questions you actually reviewed.

When you add new, distinct book titles later, extend the index into a new file:

```bash
python rag.py extend --base data/books.sqlite --source /path/to/new-books --index data/books-v2.sqlite
```

This copies the complete base index, checks that source files and title labels
are new, and embeds only the added passages if the base uses local embeddings.
It keeps the same embedding model and preserves the old index. New titles have
unverified authorship until you review and attach catalog metadata. Changed
chapters or reused titles need a fresh full build; this command does not replace
or resume an earlier index.

Open `http://127.0.0.1:8766`. Keyword search works without a model.

For semantic search and generated answers, run the first-run model picker:

```bash
python setup.py
python rag.py build --source /path/to/your/book-export --index data/books-hybrid.sqlite --embedding-model nomic-embed-text:v1.5
python app.py --index data/books-hybrid.sqlite
```

Setup describes eight options from a 271 MB mobile-scale model to a 20 GB
workstation model, with hardware suggestions and quality tradeoffs. It downloads
only the chosen answer model and embeddings. See [model choices](docs/models.md).
The Model control switches among installed options and adjusts answer budgets.

The interface combines word matching with vector similarity and shows the
passages behind an answer. You can filter to a book or just read the results.
Mixed results show Bible verses and footnotes on the left and ministry on the
right. Smaller screens stack the columns. Citation numbers stay the same across
both columns; supporting-citation links jump to the corresponding passage.
Each result has an **Expand context** control. It starts with 300 words on each
side, then lets you request 900, 2,700 and 8,100 words. It includes neighboring
sections from the same book when available. Changing a search scope clears the
old results; Bible verses and footnotes stay within their selected collections.
Set **Search results** from 1–100 for Find passages, and **Answer sources** from
1–40 for Answer, depending on the selected model. The model receives only those retrieved passages; it does not
read the entire corpus. The answer panel shows how many passages were supplied.
Larger requests can take longer and include weaker matches. For CLI questions,
use `--limit`, for example `python rag.py ask "Your question" --index data/books.sqlite --mode hybrid --limit 20`.
Choose **Short** (about 100 words), **Medium** (250), or **Detailed** (600).
The advanced option accepts a target from 50–1,500 words, within the model budget. Targets are approximate;
the answer panel shows the actual length. These controls are independent from
source count. In the CLI, use `--length detailed` or `--length custom --words 400`.
**Balanced** collection mode reserves about half the evidence for ministry books
and half for Bible verses plus footnotes. It includes both verses and notes when
available and alternates source types. Book/author filters apply to ministry;
Scripture and commentary stay labeled separately. The actual counts are shown.
The model is asked to give both groups comparable attention, while avoiding
irrelevant citations or forced agreement. Use `--collection balanced` in the CLI.
Source cards highlight query word matches and show their word/meaning ranks.
Expanded context marks the retrieved span in green. Semantic similarity ranks
the whole passage; word highlights are not a token-level explanation of that score.

“The ministry” searches the whole corpus. Questions naming Brother Lee or
Watchman Nee use verified author metadata, including jointly authored works.
Use the Author control to override that scope. Titles without verified metadata
remain searchable across the whole corpus and are excluded from author filters.

For more room to synthesize a broad topic, try the larger local model:

```bash
ollama pull qwen2.5:14b
python app.py --index data/books-hybrid.sqlite --model qwen2.5:14b
```

It needs more memory and is slower than 7B. Better source coverage and retrieval
still matter: a larger model cannot explain a book that was never indexed.

## Use a collection

```bash
python rag.py build --source /path/to/export --index data/books.sqlite --embedding-model nomic-embed-text:v1.5
python rag.py ask "Your question" --index data/books.sqlite --mode hybrid
```

Repeat `--source` for several exports. The importer reads `sections.jsonl`
exports with text, book titles, chapter labels and source links. If none are
present, it can read text, Markdown and HTML files. It skips empty/failed rows,
removes identical sections, and excludes conflicting versions instead of picking
one quietly. HTML extraction is basic; scanned PDFs and Palm PDB books need a
separate conversion step.

An archive with `books/clean_html/<title>/page_NNN.html` can be supplied directly
as `--source /path/to/books.zip`. The importer reads that page representation,
keeps export page numbers and member checksums, and ignores the archive's other
files. A `books/html_books/*.html` companion is used when a book has no page export.
Some older iSilo collections have both PDB books and matching HTML exports;
use their HTML companions. Direct decoding of iSilo PDB files is not implemented.

For a local Jubilee HTML Bible export, keep verses and numbered footnotes separate:

```bash
python bible_html.py --source /path/to/local/bible-html --output data/bible.jsonl
python rag.py build --source data/bible.jsonl --index data/bible.sqlite --embedding-model nomic-embed-text:v1.5
```

Repeat `--source` in the build command to include book exports as well. The
interface offers Bible verses and Bible footnotes as separate search scopes.
Exact references such as `John 6:63` prioritize that verse and its notes.
Numbered books also accept forms such as `1 John 1:1` and `I John 1:1`. Each
result links to the full local verse or footnote; commentary is labeled separately
from Bible text. The importer checks verse anchors and joins split verse parts.
Same-chapter ranges such as `John 6:63–65` can request up to 20 verses. Increase
the result limit if you want to see more of the range; cross-chapter ranges need
separate searches.
It does not execute the export's scripts or copy its media and navigation pages.

To attach an explicit publisher title/author catalog you already have:

```bash
python catalog.py --index data/books.sqlite --source /path/to/title-author-catalog.html --output data/books-with-authors.sqlite
```

Catalogs are matched by normalized title, never by names mentioned in a passage.
Supply several catalogs in priority order with repeated `--source`. Ambiguous
author matches stay unverified. Metadata and its checksums stay in the private index.

Build to a new index filename each time. Indexes keep source checksums, chunk
settings, an audit and the embedding model digest. An embedding model change requires a
new index; changing the answer model does not. Private exports, indexes and model files belong in ignored folders;
check staged filenames before publishing.

Large builds checkpoint every 1,024 passages. If a build is interrupted, repeat
the same build command with `--resume`. It checks source checksums and model
settings before continuing; an unfinished index is never served as complete.

## What it does

SQLite FTS5 provides keyword ranking. Nomic embeddings provide semantic ranking;
reciprocal rank fusion combines the ranked lists. Chunks retain book, section,
page and link information, so you can go back to the source. Inference uses
Ollama on this computer and rejects cloud model names.

Questions such as "What does an author say about a topic?" search the topic,
so the author's name does not crowd out relevant teaching. Broad answers use
up to eight passages by default (within the model budget), preferring two per title when searching across books.
If that leaves too few results, other ranked sections fill the requested count.
You can increase that evidence count with the Answer sources control. Vectors
are normalized and cached in memory to avoid rereading the full index per query.
Allow roughly 3 KB of vector memory per passage with the default embedding model.

Generated answers must cite supplied passages or abstain. The code checks citation
numbers and quoted phrases against the supplied text. The prompt asks for close
source terminology and phrasing, with minimal connecting wording. These checks
do not establish that every claim is supported. Please read
the sources. Local development checks cover retrieval, filtering, quotations,
context expansion and generated answers. These are selected checks, not a
quality score for a ministry collection. A reviewed question
set from the real collection is the next evaluation step.

This is retrieval and model integration work. It does not train a new LLM.
See [how the models and RAG pipeline work](docs/model_and_retrieval.md) for the
training distinction, equations, retrieval settings, generation controls,
validation evidence, limitations, and an accurate experience description.
The code is MIT licensed. Book rights remain with their owners and book text is
not distributed here. The optional [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct)
and [Nomic Embed](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5) models have
their own Apache 2.0 licenses. Model weights are downloaded separately.
The optional [Qwen2.5-14B-Instruct](https://huggingface.co/Qwen/Qwen2.5-14B-Instruct)
model also has its own Apache 2.0 license.

## Share the app code

```bash
python package_app.py --output outputs/ministry-search-rag-code.zip
```

This uses a fixed list of application code and documentation. It excludes your
books, Bible export, footnotes, indexes, models, query history, and private reports.
Recipients install the requirements and supply their own permitted collection
using the commands above. The app binds to this PC's loopback address. Preparing
a package does not send it anywhere or grant rights to redistribute book content.
See [friend setup](docs/sharing.md) for the complete installation and collection
requirements. Your localhost address is only accessible on your own computer.

Optimized research searches reusable section summaries, filters candidates by relevance and follows up on gaps. Full scan remains available when you want every scoped section examined. Both save checkpoints and link reports to original excerpts. See [Deep research](docs/deep_research.md) for the controls and coverage limits.

Advanced offers optional source diversity for answers. It retrieves a larger ranked
pool, uses existing embedding similarity to find close pairs, then asks the local
model whether a passage adds a meaningful point before replacing it. Lower the
comparison threshold to consider more pairs, or raise the comparison budget.
These comparisons cost extra time; uncertain pairs stay. Bible verses, footnotes
and ministry passages remain separate kinds, and collection/author filters still
apply. Decisions are cached locally, not included in code packages. This is a
conservative redundancy check, not a guarantee of complete conceptual coverage.

Answer check details show actual rejection reasons, including repaired attempts.
Quotation failures ask the next attempt to paraphrase with citations. An
exhausted repair budget is labeled as a check failure rather than proof that
the collection lacks an answer. Topic planning preserves the original search
question, and directly supported answers use natural ministry terminology with
citations rather than repeated editorial attribution.

## Songs and hymns

Import Songbase's documented public export into a new private index:

```bash
python songbase.py --index data/books-with-authors.sqlite --output data/books-with-songs.sqlite --dump data/songbase/english.json --download
python app.py --index data/books-with-songs.sqlite
```

Choose **Songs & hymns** to search titles, words or topics. Numbers such as
`Hymn 1040` and `Blue Songbook 10` use the export's songbook mappings; a
`Songbase 1911` query uses its separate catalog ID. Each result links to Songbase,
with verse and chorus line breaks preserved in source excerpts. Show more lyrics
opens the locally stored surrounding verses. Everything includes songs;
the balanced Bible/footnotes/ministry option keeps its existing source groups.

The default export is English. Use `--language all` with a fresh dump filename
for all available languages, or omit `--download` to import a saved full JSON
export. Incremental updates are rejected; refresh from the original base index
into a fresh output filename. The old index remains intact. Saved research jobs
keep their original eligible titles when adding this collection.

Chord markers are removed without breaking words. Identical alternate-tune
lyrics are collapsed within a song; different versions remain. Verse and chorus
text stays in the local index. Songs are labeled as lyrics, and the model is told
to distinguish them from Scripture and prose teaching. The export does not
supply reliable lyric authorship, so no author names are guessed. Songbook
entries pointing to absent song records are skipped and recorded in the import
audit; their lyrics are not invented.

Dump files, lyrics, embeddings and indexes stay under ignored `data/`. Code
packages include the importer, not the songs. Song rights remain with their
owners; the app code license does not relicense the lyrics.
[Songbase API documentation](https://github.com/ReganRyanNZ/songbase#using-the-api).

### Match a song's meaning

Songs & hymns reviews poetic meaning by default for topic and situation searches.
Conceptual query expansion and weighted embedding retrieval find candidates beyond
exact words. The local model first reads each complete song independently,
including imagery, emotional direction, speaker and present/future setting.
Supporting lyric line IDs must exist in the stored text before interpretation
is cached. A separate assessment compares the request with the whole meaning
and numbered lyric blocks: stanzas or refrains.

The default **Whole song or a single stanza** focus can recommend a song for one
particular stanza or refrain. That passage need
not be the song's main theme, but its surrounding context must support the
interpretation. A shared word does not justify changing its subject, addressee
or destination. Advanced also offers **Whole song's main theme only**.

A final comparison ranks contextual fits side by side and can omit weaker songs.
The result count can be smaller than requested. Sources explain whether the fit
is the whole song or a specific numbered stanza or refrain; that block is highlighted
inside the complete lyrics. The answer model receives those same complete lyrics.
These are model judgments, not guarantees that every metaphor is understood.

Advanced lets you turn review off or assess 8–60 candidates (32 by default).
Exact hymn numbers and complete titles use direct lookup. Initial reviews take
longer; interpretations and focus-specific assessments are cached privately.
Malformed review batches are split into smaller batches; a failed individual
review gets one retry. Valid reviews survive other failures. Unreviewed songs
are omitted, and a failed final comparison uses the validated fit scores.
Model outages stop further review calls. If no candidates can be reviewed,
ordinary retrieval is labeled explicitly. Song matching details show the
failing stage and reason; the local app log records these without lyrics.

Selection covers retrieved candidates, not every song in the catalog. Lyrics,
interpretations and caches remain under ignored private `data/`; they are never
packaged or committed. This feature does not train or fine-tune an LLM.
