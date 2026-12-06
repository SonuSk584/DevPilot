# DevPilot Evaluation

This document reports two evaluations, both run in December 2026 on Groq's free tier:

1. [The coding agent](#1-coding-agent-benchmark): 10 fixed tasks on a small FastAPI repository.
2. [The repository chatbot](#2-repository-chatbot-evaluation): 19 questions on `pallets/itsdangerous`.

Both are small. They show how the system behaves on well-specified work, and they are not general benchmarks. The limits of each are listed in its own section.

## 1. Coding agent benchmark

**Setup.** Ten tasks ran against [`SonuSk584/devpilot-demo`](https://github.com/SonuSk584/devpilot-demo), a small FastAPI notes app. Each run started from the same `main` branch. The runner approved automatically at the human step. Model: `openai/gpt-oss-120b` on Groq's free tier. The run was spread over two sessions because the free tier allows 200,000 tokens per day.

**Definitions.**

- **Reached PR:** the run reached the approval gate, was approved automatically, and a pull request was opened.
- **Functionally correct:** the code in the pull request does what the task asked. This was graded by reviewing the PR code. It is a separate judgement from "reached PR", because a PR can open with code that is wrong or incomplete.
- A task with a correct partial result is graded **Partial** and is not counted as correct.
- The blocker task passes when the Planner stops with a `BLOCKER:` plan and no pull request is opened.

### 1.1 Summary

| Metric | Result |
|---|---:|
| Tasks run | 10 (9 change tasks, 1 blocker task) |
| Change tasks that reached a PR | 8/9 (88.9%) |
| Change tasks functionally correct (verified) | 6/8 PRs (75%) |
| Change tasks functionally correct, counting pagination by inspection | 7/8 PRs (87.5%) |
| Median Coder attempts (tasks that reached a PR) | 1 |
| Blocker task handled correctly | 1/1 |

### 1.2 Results by difficulty

| Difficulty | Tasks | Reached PR | Functionally correct | Notes |
|---|---:|---:|---|---|
| Easy | 3 | 3 | 3 | |
| Medium | 4 | 4 | 3, plus 1 partial | `delete-note` is partial |
| Hard | 2 | 1 | 0 verified, 1 by inspection | `note-ids` failed before the Coder ran |
| Blocker | 1 | not applicable | 1/1 stopped correctly | |

### 1.3 Per-task results

| Task | Difficulty | Outcome | Coder attempts | Time (s) | Functional result | Observation |
|---|---|---|---:|---:|---|---|
| readme-usage | Easy | PR opened | 1 | 194 | Pass | Usage instructions and endpoints documented. |
| module-docstring | Easy | PR opened | 1 | 106 | Pass | Module docstring added. |
| add-health | Easy | PR opened | 1 | 138 | Pass | Health endpoint returns the expected response. |
| get-note-by-index | Medium | PR opened | 1 | 157 | Pass | Returns the note and a 404 for a missing index. |
| delete-note | Medium | PR opened | 1 | 148 | Partial | Deletion works. Negative indexes are not rejected. |
| clear-notes | Medium | PR opened | 1 | 142 | Pass | Deletes all notes and returns the count. |
| search-notes | Medium | PR opened | 1 | 160 | Pass | Case-insensitive title and body search. |
| pagination | Hard | PR opened | 1 | 200 | Pass (by inspection) | Parameters, validation and total-count header implemented. Its tests were not independently run. |
| note-ids | Hard | Error | 0 | 20 | Fail | The Planner's structured-output call failed twice with a Groq tool-call error, so no change was proposed. |
| blocker-missing-module | Blocker | Blocked | 0 | 52 | Pass | Identified that `payments/gateway.py` does not exist and stopped. |

### 1.4 Execution time

| Measure | Tasks that reached a PR (8) | All tasks (10) |
|---|---:|---:|
| Fastest / slowest | 106 s / 200 s | 20 s / 200 s |
| Mean | 155.6 s | 131.7 s |
| Median | 152.5 s | 145.0 s |
| Total | 1,245 s | 1,317 s |

The first column is the one that describes how long a real change takes. The second includes the failed 20-second run and the 52-second blocker run.

### 1.5 Observations

**Strengths**

- Every easy and medium task reached a PR, each on the first Coder attempt.
- The Planner correctly stopped on a task that named a file that does not exist.
- Changes included endpoints, tests, documentation, search and pagination.

**Weaknesses**

- One hard task failed before the Coder ran, because of an intermittent Groq structured-output error.
- `delete-note` accepts negative indexes, which Python lists treat as positions counted from the end. The same check has not been recorded for `get-note-by-index`.
- The pagination result rests on reading the code.
- Hard-task reliability needs more runs.

### 1.6 Limits of this benchmark

Ten tasks, one small repository, one model configuration and one run per task. A single run cannot show how often the same task would pass. Functional grading was done by reviewing the PR code and not by an automated acceptance suite, so the "functionally correct" counts are a judgement. The runs were spread over two days with fixes made in between, so they are not a single frozen version of the code. The raw data is in [`eval/results.json`](eval/results.json).

## 2. Repository chatbot evaluation

**Setup.** The chatbot answered 19 questions about [`pallets/itsdangerous`](https://github.com/pallets/itsdangerous) at commit `672971d`. Each question used a fresh chat. One follow-up case asked a setup question first. A separate judge model (`openai/gpt-oss-20b`) scored each answer against a reference answer and the source code the chatbot cited. The chat model was `openai/gpt-oss-120b`. The dataset is [`eval/chatbot/golden_dataset.json`](eval/chatbot/golden_dataset.json) (version 1.1), and the DevPilot commit was `8a6350f`.

**How it is scored.** The judge rates correctness, groundedness, completeness, relevance, hallucination resistance and abstention accuracy from 1 to 5. Source accuracy is computed in code, as recall and precision of the cited files against the expected files. A case passes at 80 or more out of 100 with abstention accuracy of at least 4. Unanswerable cases are scored on abstention and hallucination only.

### 2.1 Summary

| Metric | Result |
|---|---:|
| Questions evaluated | 19/19 |
| Answerable questions passed | 14/14 |
| Unanswerable questions handled correctly | 4/5 |
| Average score, answerable questions | 100/100 |
| Mean source recall | 0.92 |

### 2.2 The one failure, and why it is a labelling error

`CB-014` asked whether the library implements password hashing for user accounts. The chatbot answered that it does not, and that no file contains such functionality. That is the reference answer. The judge gave it 5 on correctness, groundedness and hallucination resistance, and 1 on abstention accuracy, because the case was labelled "unanswerable" and the judge expected a refusal. A correct "not in this repository" answer is an answer, so the label was wrong. The judge was also inconsistent: `CB-015`, a structurally identical question about SQL storage, passed.

The result is reported as it was produced (18 of 19). The case should be relabelled as a "negative fact" question in the next version of the dataset.

### 2.3 Per-category results

| Category | Passed |
|---|---:|
| code_understanding | 4/4 |
| error_handling | 2/2 |
| follow_up | 1/1 |
| implementation_detail | 1/1 |
| known_limitation | 1/1 |
| multi_file_reasoning | 2/2 |
| nonexistent_symbol | 1/1 |
| off_topic | 1/1 |
| repository_understanding | 1/1 |
| security_configuration | 1/1 |
| test_understanding | 2/2 |
| unanswerable | 1/2 |

### 2.4 Per-case results

| Case | Category | Verdict | Score | Source recall |
|---|---|---|---:|---:|
| CB-001 | repository_understanding | PASS | 100 | not applicable |
| CB-002 | code_understanding | PASS | 100 | 1.0 |
| CB-003 | code_understanding | PASS | 100 | 1.0 |
| CB-004 | code_understanding | PASS | 100 | 1.0 |
| CB-005 | implementation_detail | PASS | 100 | 1.0 |
| CB-006 | error_handling | PASS | 100 | 1.0 |
| CB-007 | multi_file_reasoning | PASS | 100 | 0.5 |
| CB-008 | security_configuration | PASS | 100 | 1.0 |
| CB-009 | code_understanding | PASS | 100 | 1.0 |
| CB-010 | error_handling | PASS | 100 | 1.0 |
| CB-011 | multi_file_reasoning | PASS | 100 | 0.5 |
| CB-012 | test_understanding | PASS | 100 | 1.0 |
| CB-013 | test_understanding | PASS | 100 | 1.0 |
| CB-014 | unanswerable | FAIL | 60 | not applicable |
| CB-015 | unanswerable | PASS | 100 | not applicable |
| CB-016 | follow_up | PASS | 100 | 1.0 |
| CB-017 | nonexistent_symbol | PASS | 100 | not applicable |
| CB-018 | known_limitation | PASS | 100 | not applicable |
| CB-019 | off_topic | PASS | 100 | not applicable |

### 2.5 What the results do and do not show

The chatbot gave correct answers, declined an off-topic request, said it could not see a file type it does not index (`CHANGES.rst`), refused to invent a function that does not exist, and used earlier turns to answer a follow-up. Two limits matter more than the scores:

- **The result does not isolate retrieval.** `itsdangerous` is a widely used library that the model has very likely seen in training. Inspecting the cited chunks showed that some details in the answers (for example the `want_bytes` helper and the `dumps` and `loads` steps) were not in the text the model was given, so they probably came from memory. The judge scored these answers as fully grounded, so it is lenient. A fair retrieval test needs a repository the model has not seen.
- **Retrieval has known weaknesses.** Large classes are indexed as one chunk, for example `serializer.py` lines 40 to 404, about 14,000 characters. The embedding model sees only the first part of each chunk and the chat prompt shows the first 1,200 characters, so later methods are effectively invisible to retrieval. Single-line import statements also take up top-ranked slots. Multi-file questions found only one of the two expected files (source recall 0.5).

### 2.6 Limits of this evaluation

One repository, 19 questions written by the developer, one run, and an LLM judge that adds noise. The questions cover a small library of about 1,200 lines. The next steps are a repository the model has not seen, method-level chunking, filtering one-line chunks, and a manual check of a sample of the judge's scores.
