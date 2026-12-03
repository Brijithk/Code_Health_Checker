# Design Notes: Code Health Checker

These notes explain how I approached the assignment, the decisions I made, what I traded away, and what I would do next. I have tried to keep every claim tied to something that exists in the code. Where something is only an idea, I say so.

For setup, endpoints and test commands see [`README.md`](README.md). For the full rubric see [`CODE_HEALTH_RUBRIC.md`](CODE_HEALTH_RUBRIC.md). [`ARCHITECTURE.md`](ARCHITECTURE.md) is the design I wrote before building; the implementation is smaller than that design, and the README lists the differences.

## Contents

1. [My understanding of the problem](#1-my-understanding-of-the-problem)
2. [My approach](#2-my-approach)
3. [Main design decisions and trade-offs](#3-main-design-decisions-and-trade-offs)
4. [Security, privacy and confidentiality](#4-security-privacy-and-confidentiality)
5. [Trust and correctness](#5-trust-and-correctness)
6. [Current limitations](#6-current-limitations)
7. [What I would do with more time](#7-what-i-would-do-with-more-time)
8. [My reflections](#8-my-reflections)
9. [Glossary](#9-glossary)

---

# 1. My understanding of the problem

A company that manages several client projects needs to answer a question over and over: **"Is this codebase in good shape?"** The people asking are not always the people who wrote the code. They might be a manager deciding whether to take on a project, a new developer joining one, or someone preparing a handover. They need a quick, trustworthy picture, and they need to ask follow-up questions without reading every file.

"In good shape" is not one property. I broke it into nine dimensions in [`CODE_HEALTH_RUBRIC.md`](CODE_HEALTH_RUBRIC.md): Security, Test coverage, Scalability, Performance, Error handling and reliability, Privacy and compliance readiness, Maintainability, Dependency health, and Observability. They matter by different amounts, so each has a severity tier and a weight (Critical = 3, High = 2, Medium = 1; the weights add up to 20).

## Why one overall score cannot tell the whole story

- **Averages hide the worst problem.** A project with excellent tests and a leaked credential would still average out to something that looks acceptable. That is why a Fail on a Critical dimension caps the rating at "Unhealthy" in my scoring, whatever the other scores are.
- **A score says nothing about what was never looked at.** This was the most important realisation for me. If a scanner checks two dimensions out of nine and reports "100%", the number is true but misleading. So the design reports **coverage** (how much of the rubric's weight was actually assessed) next to the score, and keeps **Not Assessed** as its own status instead of folding it into Pass.
- **Different readers need different detail.** A manager wants a headline; a developer wants the file, the line number and the fix. So scans produce individual findings with paths, line numbers and recommendations, grouped by dimension.
- **A score belongs to a moment.** The code changes. A result is only meaningful if it says which commit was scanned and when.

So the product is really three things: an honest rubric-based report, a record of what was scanned, and a way to ask questions with evidence.

---

# 2. My approach

I split the solution into seven pieces and built them roughly in this order, so that each rested on something already working.

| Piece | What it is in this project |
|-------|----------------------------|
| **Code health rubric** | Nine weighted dimensions and four statuses, written first in `CODE_HEALTH_RUBRIC.md`. The scanner and UI both follow it. |
| **GitHub integration** | Owner enters a public repo URL; `projects/github/` validates it, clones it with git, and records the commit SHA. |
| **Automated scanning** | `projects/scanner/` runs rules over the cloned files and produces findings. |
| **Reports and scoring** | `scoring.py` turns findings into dimension statuses, an assessed score and coverage; the React report page shows them. |
| **Project-based access control** | Users see only projects they are members of, with roles Owner, Maintainer and Viewer, enforced in the backend. |
| **AI code chat** | The code is split into chunks, indexed with SQLite FTS5, and a few relevant chunks are sent to an AI model per question. |
| **Citations and trust** | Answers cite snippet labels; the backend checks each citation against what was really sent, and says "insufficient evidence" when it cannot support an answer. |

## The workflow, from repository to question

1. **Set up access.** An administrator creates a Project and a membership (role Owner) in the Django admin. There is no project-creation screen; I chose not to spend time on it.
2. **Connect.** The Owner signs in and enters `https://github.com/<owner>/<repo>`. The backend validates it strictly and stores a normalised URL.
3. **Sync.** An Owner or Maintainer clicks **Fetch, scan & index**. One request takes a per-project lock, does a shallow `git clone` into a new folder, reads the commit SHA, runs the scanner and saves a `Scan` with that SHA, then rebuilds the chat index.
4. **Read the report.** The project page lists scans (commit, status, score, coverage, time). The report page groups findings by dimension, and flags critical dimensions that are Not Assessed.
5. **Enable chat.** An Owner explicitly turns on AI chat for the project (it is off by default).
6. **Ask.** A member asks a question. The backend searches that project's chunks only, sends at most six snippets to the AI, validates the citations in the answer, and returns the answer with clickable sources, or an "insufficient evidence" message.

The scanner and the indexer are separate components that both read the same cloned folder. The sync code only orchestrates them; it does not reimplement either.

## Why I prioritised a functional MVP

I chose to have one complete path working end to end (repository, scan, report, chat with citations, access control) rather than a deeper implementation of any single part. A thin but real vertical slice shows how the rubric, scanner, dashboard and chat fit together, and it exposes integration problems early. I found the Windows sync failure only because the whole path ran against a real repository. The cost is that each part is shallow: two of nine dimensions are checked, retrieval is keyword-only, and syncing is manual and synchronous. Where I limited scope I tried to make the limit visible in the product (Not Assessed, a clear error for private repositories) instead of leaving it for the reader to discover.

How the pieces depend on each other: the **rubric** defines what a finding and a score mean; the **scanner** produces findings against it; the **dashboard** renders scans without recomputing anything; and the **chat** reuses the same cloned folder through its own index. Access control wraps all of them, because every endpoint resolves the project through the user's memberships first.

---

# 3. Main design decisions and trade-offs

Each decision below follows the same shape: what I chose, why, the advantages, the trade-offs, and an alternative. **The "alternative" is something I weighed in my head or on paper; unless I say otherwise, I did not build it.**

## 3.1 Django REST Framework and React/TypeScript

- **What I chose:** a Django + DRF API and a React + TypeScript + Vite single-page app, with Tailwind for styling.
- **Why:** DRF gave me token authentication, request throttling, serializers and a clean place for permission checks. Django's ORM and admin meant I could manage users, projects and memberships without building screens for them. TypeScript catches mismatches between the UI and the API shape.
- **Advantages:** access control sits in one module (`selectors.py`: `get_project_or_404` and `require_role`) that every view calls. The frontend types mirror the serializers.
- **Trade-offs:** two separate apps and a dev proxy to run. The TypeScript types are written by hand, so they can drift from the backend; nothing generates them. There are **no automated frontend tests**; I only run the type-check and the build.
- **Alternative (not built):** a server-rendered Django app with templates. It would be simpler to deploy, but a richer interactive UI (chat panel, expandable citations, status badges) is easier in a SPA.

## 3.2 SQLite for the MVP

- **What I chose:** one SQLite file for all data, including the full-text index.
- **Why:** zero setup, and SQLite ships with FTS5, so keyword search needs no extra service.
- **Advantages:** a reviewer can run the project with two commands. Tests run against an in-memory database.
- **Trade-offs:** SQLite allows a single writer at a time, so it does not suit many concurrent syncs or users. The throttle counters live in per-process memory (I did not configure a shared cache), so they would not work across several server processes. FTS5 also depends on the SQLite build that Python was compiled with; mine has it.
- **Alternative (not built):** PostgreSQL with its built-in full-text search. It is the right production choice; it would have cost setup time for no benefit to the assignment.

## 3.3 A Python-based scanner, and its language limits

- **What I chose:** the scanner is written in Python and runs inside the Django process. Its secret detection reads only `.py` files. Its test detection recognises Python, JavaScript and TypeScript test file naming.
- **Why:** it is the language of the backend, it needs no extra tooling, and a narrow, well-tested check is better than a broad unreliable one.
- **Advantages:** simple to run, simple to test with synthetic files, and nothing from the scanned repository is ever executed; files are only read.
- **Trade-offs:** a repository in another language (for example a Node project) gets very little from the scanner. When I synced the interview repository, `server/prisma/seed.ts` was skipped from the **chat index** as likely containing a secret, but the **scanner** never looked at TypeScript files at all because its secret rules only read `.py`.
- **Alternative (not built):** wrapping established tools such as Bandit or Semgrep, or parsing code with tree-sitter. They would widen language coverage, but they add dependencies and I would have to learn their output formats to map them to my rubric honestly.

## 3.4 Rule-based checks, not a "complete code quality engine"

- **What I chose:** a small set of explicit rules, and the plain statement that only two of the nine dimensions are checked today. The other seven always produce a Not Assessed finding that says what was not checked, why, and what would be needed.
- **Why:** I could not honestly build reliable checks for scalability, privacy, observability and the rest in the time available, and I did not want the report to imply I had.
- **Advantages:** every result can be traced to a specific rule and a specific line. The report never claims more than the scanner did.
- **Trade-offs:** the product is visibly incomplete. Coverage is low, and a clean repository shows no score (see 3.5).
- **Alternative (not built):** ask an AI model to grade all nine dimensions. I rejected it because the results would be hard to reproduce or verify, and it would mean sending much more of the code to a third party.

## 3.5 A weighted rubric with separate assessment coverage

- **What I chose:** dimension status is the worst status among its findings. Points are Pass = 1.0, Needs Attention = 0.5, Fail = 0.0. The **assessed score** is the weighted average over assessed dimensions only. **Coverage** is the share of the 20 total weight that was assessed. Both are stored on the scan and shown together.
- **Why:** it keeps the headline number honest. A score computed over 2 of 9 dimensions is only meaningful if the reader can see that it covers 2 of 9.
- **Advantages:** the weights express that Security matters more than Maintainability; coverage prevents a high score from hiding what was skipped.
- **Trade-offs, and a consequence I should be upfront about:** with the current scanner, a dimension only counts as *assessed* when it Fails (secrets found, or no tests found). Security can never be Pass, and Test coverage is Fail or Not Assessed. So coverage can be at most 25% (5 of 20), and a clean repository gets **no score at all** (stored as `null`, not 0). The overall rating is computed by the scoring module but is not stored on the scan or shown in the UI; only the `scan_directory` command prints it. The weights themselves are my judgement, taken from the rubric; I did not calibrate them against real projects.
- **Alternative (not built):** a single 0 to 100 number. Simple to read, but it would force a choice about how to treat what was not checked, and every choice distorts the result.

## 3.6 Not Assessed is different from Pass

- **What I chose:** a dimension with nothing checked is Not Assessed, ranked as *worse* than Pass when picking a dimension's status, excluded from the score, and visually distinct in the UI (grey, dashed, a "?" icon, never green).
- **Why:** "we found no problems" and "we did not look" are different statements. Treating them the same would let an empty scan look healthy.
- **Advantages:** a missing check cannot quietly raise a score. Tests assert this: a project with no Python files does not get a Pass for secrets; existing test files do not make Test coverage a Pass.
- **Trade-offs:** reports full of grey boxes can look unfinished, and a stakeholder might read "Not Assessed" as a failure of the tool rather than an honest unknown.
- **Alternative (not built):** treat unchecked dimensions as neutral or as Pass. I rejected both because they overstate what is known.

## 3.7 Public GitHub repositories only

- **What I chose:** only public repositories. No GitHub token or credential exists anywhere in the code. A private repository fails with "Repository not found, or it is private."
- **Why:** the simplest private-repo design is one server-wide token. That token can read every repository it is authorised for, so an Owner of *one* project could paste *another* private repository's URL and read its code through the scanner and the chat. I did not want to ship that hole.
- **Advantages:** a whole category of credential-handling risk is absent. Git runs with a scrubbed environment, an empty credential helper and no prompts, so it cannot silently use my own cached GitHub login either.
- **Trade-offs:** most real client code is probably private, so this limits real-world usefulness a lot. It is the first thing I would change.
- **Alternative (not built):** a shared read-only token with an allowlist of owners, or per-project tokens. A GitHub App installation, where each project is explicitly authorised, is the design I would pick (see section 7). The fetch code has one function (`fetch_repository`) where such credentials would be added.

## 3.8 Unique clone directories and safe sync behaviour

- **What I chose:** each sync clones into a **new, uniquely named folder** under `~/.code-health-checker/repos/<project id>/`, then switches the project's `local_path` to it only after the scan and index succeed. Old clones are removed afterwards on a best-effort basis. A per-project lock stops two syncs overlapping.
- **Why this way:** my first version cloned into a temporary folder and then **renamed** it into place, so a failed sync would never damage the previous copy. On my Windows machine that rename failed with `WinError 5` (access denied) inside the project folder, and the API returned a generic HTTP 500. I traced it by reproducing the failure, then showing that the same clone could be renamed outside the project tree. Something was holding new folders open under the project directory; I never identified which program. So I removed the rename entirely.
- **Advantages:** a failed fetch cannot touch the previous clone. If the scan or index fails after the fetch, `local_path` is put back to the previous clone and the new one is removed. A blocked cleanup is logged and retried by the next successful sync instead of failing the request. Clones are stored outside the project tree by default.
- **Trade-offs:** blocked deletions can leave old clones on disk until the next sync. Clones are plain, unencrypted folders. There is a design cost too: an atomic rename is conceptually cleaner than "unique folder plus pointer switch".
- **Alternative:** the rename-based swap. I built it first; it is the version that failed.

## 3.9 Synchronous scanning and indexing

- **What I chose:** sync, scan and index all run inside one HTTP request (clone timeout 120 seconds), with a throttle of five syncs per minute.
- **Why:** no queue, worker process or broker to set up, and one request is easy to reason about and to test.
- **Advantages:** very little infrastructure; errors surface directly in the response.
- **Trade-offs:** a large repository can hit timeouts and ties up a server worker while it runs. I verified the working case on a small real repository (56 files indexed); I did **not** load-test large repositories. The indexer collects all chunks in memory before writing them, and there is no cap on the number of files; the only size limit is 200 MB for the clone, checked *after* the clone has finished downloading.
- **Alternative (not built):** a background job queue (for example Celery or RQ) with status polling. It is my top infrastructure improvement.

## 3.10 SQLite FTS5 and BM25 instead of vector embeddings

- **What I chose:** keyword search. Code is split into chunks, stored in an FTS5 table with English stemming, and a question is turned into keywords and matched with BM25 ranking (file path weighted above content). camelCase identifiers are split so `getUserName` matches "user name".
- **Why:** it runs locally with no extra service; it does not send the code anywhere to be indexed; it is deterministic and easy to test; and code questions often contain exact identifiers, which keyword search handles well.
- **Advantages:** simple, fast, no model cost, and results can be explained ("these chunks share these words").
- **Trade-offs:** **this is not semantic search and I do not describe it as such.** If someone asks about "payment retry" and the code says `backoff`, the relevant chunk may never be retrieved. Keywords are joined with OR, so a common word can pull in weak matches. I have **not measured** retrieval quality; I only have unit tests for specific behaviours.
- **Alternative (not built):** embeddings in a vector store, or a hybrid of both. Better recall on paraphrased questions, but another model and store to run, and every chunk would have to be sent to an embedding provider.

## 3.11 Sending selected snippets, not whole repositories, to the AI

- **What I chose:** per question, at most six chunks and 12,000 characters of code go to the AI, plus the question (500 characters maximum). If retrieval finds nothing, the AI is not called at all.
- **Why:** it limits what leaves the system, limits cost and latency, and keeps answers anchored to specific evidence.
- **Advantages:** the AI never receives the repository; each chunk is re-checked for secret-like content just before sending; there is a clear place to put limits.
- **Trade-offs:** the AI only sees what keyword search found, so questions that span many files, or are about overall architecture, are answered poorly or declined.
- **Alternative (not built):** put as much of the repository as fits into the model's context window. Simple and sometimes more accurate, but it sends far more code to a third party and costs more.

## 3.12 Citation validation, and its limits

- **What I chose:** snippets are labelled `S1` to `S6`. The prompt tells the model to cite labels and reply exactly `INSUFFICIENT_EVIDENCE` when the sources do not answer. The backend then parses the `[S#]` markers, removes any label that was not actually supplied, and takes file paths and line numbers from my stored chunks, never from the model's text. If no valid citation is left, the user gets a standard "not enough evidence" message instead of the model's answer.
- **Why:** a model can invent a plausible file name or line number. Taking those from the database removes that failure.
- **Advantages:** every citation shown is guaranteed to point to a snippet that was really retrieved and sent. The UI lets the user open each snippet and check.
- **Trade-offs:** this only proves the cited snippet **was supplied**. It does not prove the snippet supports the sentence it is attached to, and it does not check sentences that carry no citation. The system prompt asks the model to treat the code as untrusted data, but that is a request to a model, not a guarantee against prompt injection.
- **Alternative (not built):** a second verification pass that checks each claim against its cited snippet, or an evaluation set with known answers. I describe this as future work, not as something I have.

## 3.13 Owner, Maintainer and Viewer roles

- **What I chose:** three project-level roles. Viewers read results and chat; Maintainers can also sync and re-index; Owners can also set the repository and turn AI chat on or off. A user who is not a member gets **404**, not 403.
- **Why:** it maps to how teams work (people who watch, people who run, people who decide), and returning 404 avoids revealing which projects exist.
- **Advantages:** simple to explain, enforced in one place, and covered by tests for each role and for non-members.
- **Trade-offs:** roles are coarse. There is no organisation-level role and no fine-grained permission. There is no screen or endpoint for managing members; that is done in the Django admin.
- **Alternative (not built):** a permission-per-action model, or organisation-wide roles. Better for a large company, heavier than the assignment needed.

## 3.14 AI chat disabled by default, enabled explicitly by an Owner

- **What I chose:** `Project.ai_chat_enabled` defaults to `False`. Only an Owner can change it. While it is off, the chat endpoint returns 403 *before* any search or AI call, and the UI asks the Owner to confirm that snippets will be sent to the AI provider.
- **Why:** enabling chat sends pieces of a client's code to an external service. That is a business and confidentiality decision, so it should be a deliberate choice by someone with authority over the project, not a side effect of connecting a repository.
- **Advantages:** safe default; the check is on the backend, so hiding a button in the UI is not what protects the project; there is a test that the AI is never called while disabled.
- **Trade-offs:** one extra step for the Owner. The setting is per project, with no organisation-wide policy.
- **Alternative (not built):** chat always on, or a global switch.

## 3.15 Manual synchronization

- **What I chose:** a repository is fetched only when an Owner or Maintainer clicks the sync button (or runs the management command). There are no webhooks, no schedules and no polling.
- **Why:** it is the least infrastructure that works, it makes every scan a deliberate action by a named role, and it avoids background processes that I could not test well in the time available.
- **Advantages:** predictable, easy to throttle (five syncs per minute) and easy to reason about.
- **Trade-offs:** results go stale silently. Nothing tells the user that the repository has new commits, and the UI has no "this scan is older than the latest sync" indicator. Chat answers come from whatever was indexed at the last sync.
- **Alternative (not built):** GitHub webhooks or a scheduled job that re-syncs automatically. That needs a background worker (see 3.9) and a way to authenticate webhook calls.

## 3.16 Commit SHA and scan history for traceability

- **What I chose:** every sync creates a new `Scan` row holding the full commit SHA (from `git rev-parse HEAD`), the rubric version, score, coverage and timestamp. The application never updates or deletes old scans, and the project page lists them newest first.
- **Why:** a result is only meaningful if it says which version of the code it describes, and keeping history lets a reader compare results over time.
- **Advantages:** each report can be tied to an exact commit. A failed sync leaves earlier scans untouched.
- **Trade-offs:** history is **append-only by convention, not by enforcement**: the database does not prevent edits, and an admin can change rows in the Django admin. The scanner version is not stored on scans. Old findings cite line numbers from a clone that is deleted after the next successful sync, so the code they point at is no longer on disk. There is no comparison or trend view. A sync of an unchanged commit still creates a new scan (I saw this with the interview repository, which has two scans at the same SHA).
- **Alternative (not built):** database-level immutability, signed or hashed scan records, or storing the scanned source snapshot. All are heavier than the assignment needs.

---

# 4. Security, privacy and confidentiality

I separate what is **implemented** from what is **future work**. I do not claim legal compliance (GDPR, SOC 2, or any other framework) and I do not claim this is a hardened production system.

## Implemented safeguards

**Access control**
- DRF token authentication on every endpoint except login; login is rate limited.
- Every project endpoint looks the project up through the user's memberships, so a project you do not belong to is indistinguishable from one that does not exist (404). A scan is reachable only through its own project.
- Role checks (Owner, Maintainer, Viewer) are enforced in the backend. The UI hides buttons as a courtesy; it is not the protection.
- The server-side clone location (`local_path`) is never settable or returned through the API.

**Repository URL validation**
- Only `https://github.com/<owner>/<repo>` is accepted (an optional `.git` or trailing slash is normalised away). Other hosts, `http`, ssh-style addresses, `file://`, git transport helpers, embedded credentials, ports, query strings, fragments, extra path segments and names starting with `-` are rejected. It is validated again at sync time, so a bad URL placed through the admin is still refused.
- The URL is passed to git after `--` so it cannot be read as an option.

**Handling untrusted repositories**
- Cloned code is **never executed**. Git runs with hooks and templates disabled, submodules and LFS skipped, symlinks checked out as plain files, and a scrubbed environment (my API keys and tokens are not passed to git).
- The scanner's file walker does not follow symlinks and skips files over 1 MB. (The test for symlink handling is skipped on my machine; see section 6.)

**Secrets**
- The chat indexer skips environment files, key and certificate files, credential files, binary files, and **any file where the scanner's secret patterns match**. The secret check runs again on each chunk just before it is sent to the AI.
- Detected secret values are **not stored**. A finding keeps only a redacted copy of the line (`[REDACTED]` in place of the value). A test asserts the value appears nowhere in the findings.
- AI credentials come only from environment variables. Tests check that they are not in error messages or logs.

**Errors and logs**
- The API returns fixed, generic messages for failures. Details, including full tracebacks for unexpected errors, go to the server log only.

## What leaves the system: code sent to the AI provider

When an Owner has enabled chat and a member asks a question, the app sends the **question** (up to 500 characters), **up to six code snippets** (up to 12,000 characters in total) that matched the question, and the instructions text, to the Anthropic-compatible endpoint configured by environment variables. Nothing else is sent: not the whole repository, not other projects, not files the secret filter excluded.

The application does not store prompts or answers. **What the provider does with the data (logging, retention, use for training) is outside this application, and I have not verified the company gateway's policy.** Because of that, chat is opt-in and an Owner must acknowledge it. Code that must not be shared with the provider should not have chat enabled.

## Honest gaps (not implemented)

- **No encryption at rest.** The SQLite database and the cloned repositories are plain files on disk.
- **No TLS configuration in the project.** In development everything runs over plain HTTP on localhost; terminating HTTPS is a deployment task I have not done.
- **Token storage:** the browser keeps the API token in `sessionStorage` (cleared when the tab closes). Any cross-site scripting bug could read it; an HttpOnly cookie would be better.
- **No audit log** of who synced, enabled chat or asked what.
- **Defaults are for development:** `DEBUG` is on unless `DJANGO_DEBUG=0`, a fallback secret key is used if none is set, and `ALLOWED_HOSTS` is empty.
- **Secret detection is heuristic.** It can miss secrets (unusual names, encoded values, git history) and can flag harmless strings. It does not guarantee that nothing sensitive reaches the AI.
- **Prompt injection** is mitigated by instructions and citation checks, not eliminated.
- **No privacy or compliance analysis.** The rubric has a Privacy and compliance readiness dimension, but the scanner does not implement it, and nothing here certifies compliance with any law or standard.

---

# 5. Trust and correctness

A report is only useful if people can tell what it describes and how far to trust it. This is what exists today, and where it falls short.

| Mechanism | What is implemented | Limit |
|-----------|---------------------|-------|
| **Commit SHA** | Each scan stores the full 40-character SHA read with `git rev-parse HEAD`; the project also records the last synced SHA. The UI shows a short form with the full value on hover. | The chat answer itself is not stamped with a SHA. It uses whatever was indexed at the last sync. |
| **Timestamps** | `Scan.created_at` (set when the scan record is created, so effectively its start) and `Project.last_synced_at`. | No separate "finished at" for a scan and no commit date. |
| **Rubric versioning** | Each scan stores `rubric_version` (currently `1`). | The scanner has a version constant (`0.1`) but it is **not saved** on scans, so a stored result cannot say which scanner build produced it. |
| **Scan history** | Every sync creates a new scan; the application code never edits old scans. The project page lists them newest first. | "Never edited" is by convention; the database does not enforce it (an admin can edit rows). There is no "this scan is out of date" indicator and no trend or comparison view. |
| **Findings** | Each has a dimension, status, severity, file path, line number and recommendation. | Old findings point at line numbers of an older commit whose clone has been deleted, so the code they refer to is no longer on disk. |
| **Source citations** | Labels are checked against the snippets actually sent; paths and line ranges come from stored chunks; the UI can show each snippet. | See below. |
| **Insufficient evidence** | Returned when retrieval finds nothing (and the AI is not called), when the model replies `INSUFFICIENT_EVIDENCE`, or when no valid citation survives validation. | A "supported" answer can still be wrong. |

## What citation validation does and does not prove

It **does** confirm that every citation shown refers to a snippet that was retrieved and sent to the AI, and that the file path and line numbers are the ones I stored, not ones the model wrote.

It **does not** confirm that the sentence is true, that the snippet really supports it, that the answer is complete, or that uncited sentences are correct. A model can attach a real label to a claim the snippet does not back up. The mitigation is for the reader: every source can be opened and read next to the answer. I have not built automated claim checking, and I do not want to imply I have.

---

# 6. Current limitations

These are limitations I verified in the code or in testing, not guesses.

**Scanner**
- **Only two of nine dimensions are checked.** Scalability, Performance, Error handling, Privacy and compliance, Maintainability, Dependency health and Observability are always Not Assessed. Security beyond secret detection is also Not Assessed.
- **Language coverage is narrow.** Secret detection reads `.py` files only. A repository with no Python gets Not Assessed for secrets.
- **Test coverage is not measured.** The scanner only checks that test files exist; it never runs tests or computes coverage.
- **Detection is pattern-based**, so both missed secrets and false alarms are possible. Git history is not scanned.
- **No rule produces Needs Attention yet.** Results are Pass, Fail or Not Assessed.
- **The overall rating** (Healthy, At Risk, and so on) is computed but not stored or shown in the web UI.

**GitHub and processing**
- **Public repositories only**, default branch only, shallow clone.
- **Large repositories:** sync runs inside a web request; the indexer holds all chunks in memory; there is no cap on file count; the 200 MB size limit is checked after the download. I did not test large repositories.
- **No webhooks or scheduled scans.** Syncs are manual.
- **Windows:** I developed and tested on Windows 11 only. I have not run it on Linux or macOS.
- Git must be installed on the server.

**AI chat**
- **Keyword retrieval only.** No embeddings, no semantic search, no re-ranking, and I have not measured retrieval quality.
- Citation validation checks that snippets were supplied, not that statements are correct.
- Chat history is not stored; each question is independent; there is no streaming.
- Snippets go to an external provider whose policy I have not verified.

**Platform and testing**
- The test suite has **127 tests: 126 pass, 1 is skipped, none fail.** The skipped test checks that symlinks are not followed; it skips itself because my machine cannot create symlinks, so that safeguard is implemented but **not verified by a test here.**
- Git and the AI API are **mocked** in tests. That kept the tests fast and offline, but it is also why they did not catch the Windows rename failure (see section 8).
- There are **no automated frontend tests**, and the browser flow was not covered by an automated end-to-end test.
- SQLite limits concurrency; throttle counters are per process; there is no project-creation or member-management UI.

---

# 7. What I would do with more time

I would work roughly in this order. The order reflects what decides whether the tool is *useful*, then whether it is *reliable*, then whether it is *safe to put real client data into*.

**1. Dependency health: vulnerability and licence analysis, plus broader language-aware scanning.**
*Why:* today seven of nine dimensions say "Not Assessed", so the report is honest but thin. Dependency analysis is a good first step because manifests such as `requirements.txt` and `package.json` are easy to parse, and known-vulnerability and licence data is available from public sources. It would raise coverage quickly with checks that are reproducible. Next I would add language-specific rules (starting with JavaScript/TypeScript, since the interview repository was one), either with a parser such as tree-sitter or by wrapping established tools. This comes first because it directly improves the main thing the tool exists to do.

**2. Private repository support through a GitHub App.**
*Why:* real client code is mostly private, so without this the tool covers only a minority of real projects. A GitHub App lets a project be authorised explicitly, with short-lived read-only tokens limited to chosen repositories. That avoids the shared-token problem I described in 3.7. It is the single biggest step from demo to real use, and it must come with the next two items.

**3. Background jobs for sync and indexing.**
*Why:* running everything inside a web request limits repository size and ties up server workers. A queue with status polling makes large syncs reliable, allows retries and progress reporting, and lets me cap memory use by streaming chunks into the database. I would also add a file-count limit and apply the size limit before downloading everything.

**4. Production hardening: a production database, monitoring, audit logs, deployment security.**
*Why:* this is a gate rather than a feature. Before real client code enters the system I would want PostgreSQL, HTTPS, `DEBUG` off with proper secrets and allowed hosts, encryption at rest for the database and clones, HttpOnly cookie authentication, a shared throttle cache, error monitoring, and an **audit log** of who synced, enabled chat and asked questions.

**5. Frontend project and membership management.**
*Why:* the roles only help if people can use them. Today an administrator must use the Django admin to create projects and add members. A proper screen (with an Owner-only member list) makes the access model something a project owner can actually operate and review.

**6. Semantic or hybrid retrieval.**
*Why:* it would fix the vocabulary-mismatch weakness of keyword search. I would add it *after* building an evaluation set (item 7), so I can show it actually improves answers instead of assuming it does. Hybrid (keyword plus embeddings) is attractive because exact identifiers still matter in code.

**7. More robust AI evaluation and citation verification.**
*Why:* right now my confidence in answers rests on a few unit tests and manual spot checks. I would build a small set of questions with known answers per sample repository, measure retrieval (did the right chunk come back?) and answer quality, and add a verification step that checks each claim against its cited snippet. This turns "I think it works" into numbers, and it should run before any retrieval change.

**8. Performance and load testing, and automated coverage measurement.**
*Why:* I have never tested large repositories or many simultaneous users, so I cannot say where the limits are. Separately, running a project's tests in a sandbox to get real coverage figures would let the Test coverage dimension reach Pass or Needs Attention honestly instead of stopping at "tests exist".

Two smaller items I would fold in early because they are cheap: saving the scanner version on each scan, and adding a "scanned commit is older than the latest sync" indicator.

---

# 8. My reflections

**On honest assessment.** The decision I am most comfortable defending is the least flashy one: a result must be able to say "I don't know." Early on it would have been easy to let unchecked dimensions drift into a neutral or passing state, and the dashboard would have looked far more impressive. But a report that looks healthy because it did not look is worse than no report, since someone may rely on it. The cost is real: with my current scanner the coverage figure is low, a clean repository shows no score, and the report is full of grey "Not Assessed" boxes. I would rather explain that than hide it. It also gave me a rule I could test, and the tests that assert Not Assessed never becomes Pass are among the ones I trust most.

**On security boundaries.** I tried to put each boundary where it cannot be bypassed from the browser. Hiding a button is not security, so role checks, membership checks and the AI opt-in all live in the backend. I chose to refuse private repositories rather than ship a shared token, because I could see that a convenient design would let one project's Owner reach another's code. I also drew a line around the AI provider: it sees a few snippets per question, never the repository, and chat is off until an Owner chooses otherwise. I am equally aware of what is *not* protected: the data is not encrypted at rest, there is no audit log, and I cannot vouch for the provider's retention policy. A boundary I have not built is better stated than implied.

**On a bug my tests did not catch.** The sync worked in my tests and then returned HTTP 500 on a real Windows machine. The cause was a directory rename that failed because something was holding the new folder open. My tests had mocked git, so they never performed a real clone and rename. Two things followed. First, the generic error handling that kept internals out of the API also hid the real exception from me, so I added server-side logging with full tracebacks while keeping the API response generic. Second, I changed the design so it no longer depends on the fragile operation, and I added regression tests that simulate the blocked rename and blocked cleanup. I also ran the real sync against the real repository afterwards. The lesson was that mocks check my assumptions, not the environment, so a real run still matters.

**On the MVP versus production.** I tried to be disciplined about what to build. I used SQLite, a synchronous request and keyword search because each was the smallest thing that worked and could be tested, and because each can be replaced later (a queue, PostgreSQL, embeddings) without redesigning the data model or the access control. What I did *not* trade away were correctness boundaries: access control, citation checking, the refusal to execute cloned code, and the treatment of secrets. Where I cut scope I tried to cut it visibly: seven dimensions are Not Assessed, not quietly passed; private repositories fail with a clear message, not a partial feature. If I were advising the next person, I would say the order of work matters: widen what the scanner honestly checks, then private repositories, then reliability, and treat production hardening as a gate before real client data goes in.

---

# 9. Glossary

For anyone reading these notes who wants the terms in one place.

- **Rubric dimension:** one of the nine areas of code health (for example Security). Each has a severity tier and a weight.
- **Status:** Pass, Needs Attention, Fail or Not Assessed.
- **Not Assessed:** the scanner did not or could not check that area. It is never counted as Pass.
- **Coverage:** the share of the rubric's total weight (20) that was actually assessed in a scan.
- **Assessed score:** the weighted average over only the dimensions that were assessed.
- **Commit SHA:** the 40-character identifier of one exact version of the code in git.
- **Shallow clone:** a git download of only the latest commit, not the whole history.
- **RBAC:** role-based access control: what you can do depends on your role (here Owner, Maintainer or Viewer, per project).
- **FTS5:** SQLite's built-in full-text search feature.
- **BM25:** a standard ranking formula that scores text chunks by how well they match the search words.
- **Chunk:** a 50-line slice of a file (5 lines overlap with the next) stored with its file path and line numbers.
- **RAG (retrieval-augmented generation):** finding relevant pieces of text first, then giving only those to an AI to answer from.
- **Embeddings / vector search:** representing text as numbers so that similar *meaning* can be found even with different words. **Not implemented here.**
- **Prompt injection:** text inside the data (for example a comment in code) that tries to give the AI instructions.
- **Citation validation:** checking that each source the AI cites was really one of the snippets it was given.
