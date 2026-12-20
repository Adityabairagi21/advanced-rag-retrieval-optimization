# Advanced RAG and Retrieval Optimisation

Ask questions about your own documents and get answers with sources. The application contains two systems: a conventional RAG baseline and an advanced one. Both can be compared with real experiments.

Everything runs on your computer. No GPU and no API key are needed.

![Chat](docs/chat.png)

## Results

<!-- results -->
**Retrieval**, 67 test questions that have an answer in the documents, without query transformation:

| Measure | Baseline | Advanced | Change | 95% interval |
|---|---|---|---|---|
| Recall@5 | 0.970 | 1.000 | +0.030 | +0.000 to +0.067 |
| Precision@5 | 0.218 | 0.227 | +0.009 | +0.000 to +0.021 |
| MRR | 0.860 | 1.000 | +0.140 * | +0.076 to +0.210 |
| nDCG@5 | 0.881 | 1.000 | +0.119 * | +0.067 to +0.178 |
| Retrieval time | 0.01 s | 0.32 s | +0.31 s * | +0.30 s to +0.33 s |

\* The interval does not contain zero, so this change is probably not chance.

**Answers**, 8 test questions, all techniques, processor only:

| Measure | Baseline | Advanced | Change | 95% interval |
|---|---|---|---|---|
| Context relevance | 29% | 20% | -9% | -26% to +0% |
| Correct answers | 100% | 100% | +0% | +0% to +0% |
| Answer faithfulness | 71% | 71% | +0% | +0% to +0% |
| Answer relevance | 100% | 79% | -21% * | -43% to -7% |
| Correct citations | 100% | 100% | +0% | +0% to +0% |
| Right to answer or refuse | 100% | 100% | +0% | +0% to +0% |
| Total response time | 11.33 s | 14.48 s | +3.15 s | -1.76 s to +9.71 s |

\* The interval does not contain zero, so this change is probably not chance.

With only 8 questions, one question changes a score by 12 points or more. Read this table as an indication.

Details and the effect of each technique: [experiment report](docs/EXPERIMENT_REPORT.md).
<!-- /results -->

## Start

You need Python 3.12 and [Ollama](https://ollama.com), or Docker.

```
python -m venv .venv
.venv\Scripts\activate                 # Linux and macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m ragapp.documents.ocr         # optional: language file for scanned pages (4 MB)
ollama pull qwen3:4b-instruct-2507-q4_K_M
streamlit run app.py
```

Open http://localhost:8501, go to **Documents** and add your files or the 21 sample documents.

Ollama in Docker: `docker compose up -d`, then `docker compose exec ollama ollama pull qwen3:4b-instruct-2507-q4_K_M`.

The embedding and reranking models (about 180 MB) are downloaded on first use. Settings can be changed on the Settings page or in `.env` (see `.env.example`).

## What it does

| Area | Features |
|---|---|
| Documents | PDF, scanned PDF (Tesseract OCR), DOCX, DOC, PPTX, PPT, XLSX, XLS, CSV, TXT, Markdown, JSON, HTML, XML. Several files at once, progress, duplicates are skipped |
| Places | Page, slide, section, sheet and rows are kept for every chunk and shown in the citations |
| Problems | Empty, damaged, locked and unsupported files stay in the list with the reason. Unread pages and pictures are reported |
| Baseline | Chunks, MiniLM embeddings, ChromaDB, one vector search, answer with citations |
| Hybrid search | Vectors and BM25, joined by Reciprocal Rank Fusion with adjustable weights |
| Contextual chunks | The document name and the section are added to the text that is searched. Neighbouring chunks are added to the context |
| Query transformation | Follow-up questions, several wordings, questions with several parts or meanings |
| Filters | Document, type, page, section, author and date, also combined |
| Reranking | Cross-encoder, with the order before and after |
| Answers | Streaming, citations, opens the source page with the passage marked. Says so when the documents have no answer |
| Evaluation | Recall@K, Precision@K, MRR, nDCG@K, context relevance, faithfulness, answer relevance, correctness, latency |

## How it works

```mermaid
flowchart LR
  F[Files] --> D[Detect type] --> R[Readers and OCR] --> C[Clean and chunk]
  C --> E[Embeddings with cache] --> V[(ChromaDB)]
  Q[Question] --> B[Baseline: vector search]
  Q --> T[Query transformation] --> H[Vectors + BM25] --> U[RRF fusion] --> X[Cross-encoder] --> N[Neighbour chunks]
  V --> B
  V --> H
  B --> P[Prompt with sources]
  N --> P
  P --> L[Ollama] --> K[Check every sentence] --> A[Answer with citations]
```

Both systems use the same chunks, the same prompt, the same model and the same checks. Only the retrieval is different.

| Folder | Content |
|---|---|
| `ragapp/documents` | Type detection, readers, OCR, cleaning |
| `ragapp/chunking.py`, `embeddings.py`, `vector_store.py`, `library.py` | Index and document library |
| `ragapp/retrieval` | Baseline, hybrid search, filters, query transformation, reranking |
| `ragapp/generation` | Prompt, Ollama client, answer checks |
| `ragapp/evaluation` | Metrics, judges, experiments, report |
| `ui`, `app.py` | Streamlit pages |
| `data` | Sample documents and 170 questions |
| `reports` | Measured results |

## Tests and experiments

```
pytest                                                 # no language model needed
pytest -m ollama                                       # with the real model
python -m ragapp.evaluation.experiment --retrieval-only
python -m ragapp.evaluation.experiment --limit 8       # with answers
python -m ragapp.evaluation.report                     # writes docs/EXPERIMENT_REPORT.md and the table above
```

Experiments can also be started on the Experiments page.

## Limits

- The sample documents are short and invented. Results on long, real documents can be lower.
- Without a GPU an answer takes some time. A smaller model is faster but makes more mistakes.
- Old `.doc` files are read without headings. Pictures inside documents are not read, except scanned PDF pages.
- There are no user accounts. The application is made for one person on one computer.
- Some lines in documents that look like instructions to an AI are removed before the model sees them. This does not stop every attack.
