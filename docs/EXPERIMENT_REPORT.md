# Experiment report

All numbers were measured on 2026-12-20 and are written into this file by `python -m ragapp.evaluation.report`. The raw results are in `reports/`.

## Setup

- 21 sample documents in 13 formats about an invented company, 95 chunks.
- Model `qwen3:4b-instruct-2507-q4_K_M`, embeddings `sentence-transformers/all-MiniLM-L6-v2`, reranker `cross-encoder/ms-marco-MiniLM-L6-v2`. K = 5. No GPU.
- Both systems use the same chunks, prompt, model and checks. Only the retrieval is different.
- The questions are split into development and test questions. Only test questions are reported. A part of them comes from an earlier project with the same answer checks.
- The collection is small, so finding the right passage is easier than in a large library. A perfect retrieval score here does not mean a perfect score elsewhere.
- Some documents are hard on purpose: two manuals have the same sentences and different numbers, and two price lists have the same products.

## Results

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

## Effect of each technique

| Settings | Recall@5 | Precision@5 | MRR | nDCG@5 | Retrieval time |
|---|---|---|---|---|---|
| Baseline: vector search | 0.970 | 0.218 | 0.860 | 0.881 | 10 ms |
| + Contextual chunks | 0.978 | 0.221 | 0.922 | 0.931 | 9 ms |
| + Hybrid search with BM25 and RRF | 0.985 | 0.224 | 0.951 | 0.955 | 9 ms |
| + Cross-encoder reranking | 1.000 | 0.227 | 1.000 | 1.000 | 444 ms |
| All, but without contextual chunks | 0.933 | 0.209 | 0.906 | 0.913 | 333 ms |

Query transformation was not measured on its own, because it needs the language model for many questions and no GPU was used.

## Measures

- **Retrieval.** Every question has quotes that must be in the retrieved chunks. Relevance is yes or no. Precision is low by design: most questions have one relevant chunk, and 5 are retrieved.
- **Correct answers.** All expected facts are in the answer. If the documents have no answer, only a refusal is correct.
- **Faithfulness.** A separate language inference model decides if the cited passages prove each sentence. On 12 true and 12 false control statements it accepted 10 true ones and rejected 8 false ones.
- **Context relevance and answer relevance.** Judged by the same language model that writes the answers, so they are less independent.
- **Difference.** The 95% interval comes from a bootstrap over the paired questions.

## Every answer

| Question | Baseline | Advanced |
|---|---|---|
| How much is overtime paid on a public holiday? | correct (answered) | correct (answered) |
| After how many failed logins is an account locked? | correct (answered) | correct (answered) |
| When is the fire alarm tested? | correct (answered) | correct (answered) |
| How many inverters did the solar pilot have, and what brand were they? | correct (partial) | correct (partial) |
| What was the revenue of Meridian Instruments in 2025? | correct (refused) | correct (refused) |
| How long is the warranty of the FlowMeter F20? | correct (answered) | correct (answered) |
| How much is the inspection of a device that needs repair? | correct (answered) | correct (answered) |
| How long is the safety training for new colleagues? | correct (answered) | correct (answered) |
