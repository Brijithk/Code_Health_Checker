# Code Health Checker

A web-based tool that helps project managers and technical leads understand the health of a software project through automated code checks and AI-powered code exploration.

The application allows authorised users to connect a GitHub repository, run a code health scan, review findings, and ask questions about the actual source code using an AI chat interface.

## 1. My Approach

I approached this assignment as a tool that should help technical leads make better decisions about a codebase, rather than simply produce a list of code issues.

I focused on three main areas:

- **Code health assessment:** Define a rubric covering important software quality dimensions and evaluate the repository against the checks that can currently be automated.
- **Access and confidentiality:** Ensure users can only access projects they are authorised to view, and make the use of external AI services an explicit choice.
- **AI-assisted code understanding:** Allow users to ask questions in plain English and receive answers based on relevant source-code evidence, with file paths and line references.

I also prioritised transparency. When the scanner cannot reliably assess a particular dimension, it reports it as "Not Assessed" rather than assuming that the code is healthy.

## 2. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, Django, Django REST Framework |
| Database | SQLite |
| Authentication | Token-based authentication |
| Code analysis | Custom Python scanner |
| Code retrieval | SQLite FTS5 and BM25 |
| AI integration | External AI API |
| Version control | GitHub HTTPS repository integration |

## 3. Main Features

### Project Management and Access Control

- Users can view only projects they are authorised to access.
- Project membership supports Owner, Maintainer and Viewer roles.
- Owners can manage repository settings and enable or disable AI chat.
- Maintainers and Owners can synchronise repositories.
- Viewers can access scan reports and use AI chat when it is enabled.
- Project creation and membership management are handled through Django Admin.

Project-level permissions are enforced on the backend, not just hidden in the frontend. Requests from users who are not project members receive a 404 response.

### Code Health Scanning

The scanner evaluates repositories using a rubric with nine dimensions:

1. Security
2. Test Coverage
3. Scalability
4. Performance
5. Error Handling and Reliability
6. Privacy and Compliance Readiness
7. Maintainability
8. Dependency Health
9. Observability

Each dimension has an importance level and a weight.

The current implementation includes automated checks for:
- Hardcoded-secret patterns in supported Python files.
- Presence of supported Python and JavaScript/TypeScript automated test files.

The remaining dimensions are marked as Not Assessed because their checks have not yet been implemented.

### Scoring and Assessment

The scoring system uses three assessment outcomes:

- **Pass:** The implemented check passes.
- **Needs Attention:** The check identifies an issue that requires attention.
- **Fail:** The check identifies a failing condition.
- **Not Assessed:** There is insufficient automated evidence to evaluate the dimension.

Pass, Needs Attention and Fail use weighted scores of 1.0, 0.5 and 0.0 respectively.

Not Assessed dimensions are excluded from the score. Their weights are not treated as successful results.

Critical dimensions that are Not Assessed also prevent the project from being presented as Healthy.

This approach avoids giving a misleadingly positive result when important areas have not been evaluated.

### GitHub Repository Synchronisation

- Supports public GitHub repositories over HTTPS.
- Fetches repository code using a shallow clone.
- Records the commit SHA associated with a scan.
- Runs scanning and code indexing after synchronisation.
- Preserves the previous working repository state if a new synchronisation fails.
- Uses separate clone directories and a per-project lock to reduce conflicts.

The scanner does not execute the cloned repository's code.

### AI Code Chat

Users can select an authorised project and ask questions about its source code in plain English.

The implementation uses a retrieval-based approach:

1. Source files are indexed locally.
2. SQLite FTS5 performs keyword-based full-text search.
3. BM25 ranks the matching results.
4. Relevant code chunks are sent to the AI model as context.
5. The model generates an answer based on the retrieved snippets.
6. The response includes source citations with file paths and line numbers.

The current implementation limits each question to a maximum of six retrieved chunks and 12,000 characters of code context.

If no relevant code is retrieved, the AI model is not called. If the available evidence is insufficient, the application returns an insufficient-evidence response instead of encouraging the model to guess.

### Security and Privacy

- Project access is checked on the backend.
- AI chat is disabled by default.
- Only a project Owner can enable AI chat.
- Enabling AI chat requires acknowledgement that relevant code snippets may be sent to an external AI provider.
- Secret-like files and chunks are filtered before indexing and before being sent to the AI service.
- Detected secrets are stored in redacted form.
- The AI response display also applies heuristic redaction to credential-shaped values.

The application currently does not store AI chat history.

## 4. Main Design Decisions and Trade-offs

### A. Separate the Scanner from the AI Chat

I kept automated scanning and AI-assisted code exploration as separate capabilities.

The scanner uses deterministic rules for checks that can be evaluated programmatically. AI chat is used for questions that require understanding and connecting information across source files.

**Why:** Automated checks are more predictable for specific conditions, while AI is more useful for explaining code and exploring relationships.

**Trade-off:** The scanner cannot understand every architectural or business-logic issue, and AI responses are not guaranteed to be correct.

### B. Use "Not Assessed" Instead of Assuming a Pass

I chose to distinguish between a failed check and a dimension that has not been evaluated.

**Why:** A project should not receive a healthy result simply because the tool does not yet have checks for a particular area.

**Trade-off:** Reports can have limited assessment coverage, and the overall score may be unavailable or based on only a small part of the rubric.

### C. SQLite FTS5 and BM25 Instead of Vector Search

For code retrieval, I used SQLite FTS5 with BM25 ranking rather than introducing a vector database and embedding pipeline.

**Why:** It keeps the application simpler, avoids additional infrastructure, and provides useful keyword-based retrieval for code questions.

**Trade-off:** Keyword search may miss conceptually related code when the question uses different terminology. Semantic retrieval could improve this later.

### D. Limit the Context Sent to the AI Model

I retrieve only a small number of relevant chunks instead of sending the entire repository to the AI model.

**Why:** Large repositories can exceed model context limits, increase cost, and expose more source code than necessary.

**Trade-off:** Some questions require information spread across more files than the retrieval limit allows.

### E. Validate Citations on the Backend

The backend checks that citation IDs in an answer refer to snippets actually supplied to the AI model.

File paths and line numbers come from the indexed source chunks rather than being accepted directly from the model.

**Why:** This makes it easier to trace answers back to the repository.

**Trade-off:** Citation validation confirms that a snippet was provided to the model. It does not guarantee that the model's explanation is factually correct or that the cited snippet fully supports its claim.

### F. Public GitHub Repository Support

I limited repository synchronisation to public GitHub HTTPS repositories.

**Why:** This avoids implementing and securely managing private repository credentials within the available development time.

**Trade-off:** Private repositories and other Git hosting providers are not supported.

### G. Keep Project Permissions in the Backend

The backend checks project membership and role permissions for protected operations.

**Why:** Frontend restrictions alone are not sufficient because API requests can be made directly.

**Trade-off:** This requires permission checks across multiple API endpoints, but provides a stronger security boundary.

### H. Synchronous Processing

Repository synchronisation, scanning and indexing currently run through synchronous request workflows.

**Why:** This kept the implementation straightforward and avoided adding background-worker infrastructure for the MVP.

**Trade-off:** Large repositories may take longer to process, and long-running requests are not ideal for production workloads.

## 5. Current Limitations

I have intentionally documented the current implementation rather than presenting planned functionality as completed.

- Only some rubric dimensions have automated checks.
- Security scanning is limited to supported Python files and selected hardcoded-secret patterns.
- Test coverage is not measured by executing tests or calculating actual coverage percentages.
- The current scanner does not provide comprehensive security, dependency, performance or architecture analysis.
- FTS5 retrieval is keyword-based rather than semantic.
- Only public GitHub HTTPS repositories are supported.
- Repository synchronisation and indexing are synchronous.
- AI citation validation does not guarantee factual correctness.
- Prompt injection risks are reduced through instructions and source filtering but are not completely eliminated.
- AI chat history is not persisted.
- Automated frontend and end-to-end test coverage is not currently available.

## 6. What I Would Do With More Time

If I had more development time, I would prioritise the following improvements.

### 1. Expand the Code Health Checks

Implement meaningful checks for all nine rubric dimensions.

For example:
- Security: authentication, authorisation, injection risks and insecure configurations.
- Test Coverage: execute supported test suites and collect actual coverage reports.
- Scalability: identify architectural and database-query concerns.
- Performance: detect inefficient operations and potential bottlenecks.
- Reliability: identify missing error handling and resilience concerns.
- Privacy: inspect sensitive-data handling and configuration.
- Maintainability: identify complex or duplicated code.
- Dependency Health: detect outdated and vulnerable dependencies.
- Observability: check logging, monitoring and error-reporting practices.

I would also improve language support so the scanner can analyse different repository types consistently.

### 2. Improve Code Retrieval

Introduce hybrid retrieval combining keyword search and semantic search.

This would help retrieve relevant code even when the user's question does not use the exact words found in the source files.

I would also explore symbol-aware indexing so that functions, classes, imports and relationships between files can be retrieved more accurately.

### 3. Move Long-Running Operations to Background Jobs

Introduce a background task system for repository synchronisation, scanning and indexing.

This would allow the frontend to display progress and avoid holding HTTP requests open during lengthy operations.

### 4. Improve Repository Security

Add support for private GitHub repositories using secure, scoped credentials.

I would also strengthen repository validation, resource limits, cleanup handling and isolation of repository processing.

### 5. Improve AI Reliability

- Add stronger protection against prompt injection.
- Improve evidence evaluation and citation relevance.
- Detect when retrieved snippets do not sufficiently support an answer.
- Add optional conversation history with appropriate access controls and retention policies.
- Provide better handling of large, multi-file questions.

### 6. Expand Testing and Monitoring

- Add frontend component tests.
- Add end-to-end tests for authentication, permissions, scanning and AI chat.
- Add integration tests for repository synchronisation.
- Test with larger repositories and different programming languages.
- Introduce structured logging and operational monitoring.

### 7. Improve User Experience

Add project creation and member-management screens, scan history comparisons, richer findings filters, background scan progress and clearer explanations of rubric results.

## 7. Conclusion

The main goal of this project was to build a practical tool that combines automated code checks with AI-assisted code understanding.

I prioritised backend-enforced access control, transparent assessment results, limited and evidence-based AI context, and clear handling of areas the scanner cannot yet evaluate.

The current implementation is an MVP rather than a complete static-analysis or security platform. With more time, I would focus first on expanding automated checks, improving retrieval accuracy, and making repository processing more scalable.