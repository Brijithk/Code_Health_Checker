# Code Health Rubric

This rubric defines how a code-health scanner scores a repository across nine dimensions. Each dimension has a severity tier and a weight.

## Overview

| # | Dimension | Severity | Weight |
|---|-----------|----------|--------|
| 1 | Security | Critical | 3 |
| 2 | Test coverage | High | 2 |
| 3 | Scalability | Critical | 3 |
| 4 | Performance | High | 2 |
| 5 | Error handling and reliability | High | 2 |
| 6 | Privacy and compliance readiness | Critical | 3 |
| 7 | Maintainability | Medium | 1 |
| 8 | Dependency health | High | 2 |
| 9 | Observability | High | 2 |

Total weight: 20.

## Status Definitions

Every dimension receives exactly one status:

- **Pass**: Evidence was inspected and meets the bar. No significant gaps.
- **Needs Attention**: Evidence was inspected and shows gaps that are real but not immediately dangerous. Fix in the normal planning cycle.
- **Fail**: Evidence was inspected and shows serious gaps or active risk. Fix before release or treat as a blocker.
- **Not Assessed**: The scanner could not gather enough evidence to judge. Causes include missing access, an unsupported language or stack, absent artifacts, or out-of-scope areas.

### Not Assessed rule (mandatory)

**Not Assessed must never count as Pass.** It is not a neutral or favorable result. It means unknown risk.

- Never convert Not Assessed to Pass, and never treat it as equivalent to Pass in any average, threshold, or gate.
- Absence of findings is not evidence of health. A scanner that did not look must report Not Assessed, not Pass.
- Every Not Assessed result must state **what** could not be checked and **why**, and what would be needed to assess it.
- Critical dimensions (Security, Scalability, Privacy and compliance readiness) that are Not Assessed must be flagged prominently in the report summary.

### Scoring

Points per status: Pass = 1.0, Needs Attention = 0.5, Fail = 0.0.

Not Assessed is excluded from the earned-points numerator **and is reported separately**, never as a Pass. To keep it from inflating results:

1. Compute `Assessed score = sum(weight × points) / sum(weight of assessed dimensions)`.
2. Compute `Coverage = sum(weight of assessed dimensions) / 20`.
3. Always report both numbers together. A high score with low coverage is not a healthy result.
4. Overall rating:
   - **Healthy**: Coverage ≥ 100%, no Fail, and Assessed score ≥ 0.85.
   - **At Risk**: any Needs Attention, or Assessed score < 0.85.
   - **Unhealthy**: any Fail on a Critical dimension, or Assessed score < 0.5.
   - **Incomplete**: Coverage < 100% and the result would otherwise be Healthy. A repository cannot be rated Healthy while any dimension is Not Assessed.

Any Fail on a Critical dimension caps the overall rating at Unhealthy regardless of other scores.

---

## 1. Security — Critical (weight 3)

### Why it matters
Security flaws lead to data breaches, account takeover, financial loss, and legal exposure. They are costly to fix after exploitation and often affect every user at once.

### What the scanner should inspect
- Hardcoded secrets, API keys, tokens, and credentials in code, config, history, and CI files.
- Authentication and authorization: session handling, password storage, access checks on every endpoint, privilege escalation paths.
- Input validation and output encoding: injection (SQL, command, template), XSS, CSRF, SSRF, path traversal, unsafe deserialization.
- Transport and storage encryption: TLS enforcement, encryption at rest, key management.
- Security headers, CORS policy, cookie flags, rate limiting.
- Infrastructure-as-code and container configuration: overly broad permissions, public resources, running as root.
- CI/CD security: pinned actions, secret handling, protected branches.
- Presence of security tooling (SAST, secret scanning) and a vulnerability disclosure process.

### Criteria
- **Pass**: No secrets in code or history. Authn/authz is enforced consistently. Inputs are validated and outputs encoded. Encryption is in place in transit and at rest where applicable. No known exploitable vulnerabilities. Security scanning is automated.
- **Needs Attention**: No exploitable issues found, but hardening gaps exist, such as missing security headers, inconsistent validation in low-risk areas, no automated security scanning, or missing rate limiting.
- **Fail**: Any of: committed live secrets, missing or bypassable authentication/authorization, exploitable injection/XSS/SSRF, plaintext password storage, sensitive data transmitted unencrypted, or critical unpatched exploitable flaws.
- **Not Assessed**: Source for auth, API, or config layers was not accessible, or the scanner cannot analyze the stack. Do not report Pass because "nothing was found" when the relevant code was not scanned.

---

## 2. Test coverage — High (weight 2)

### Why it matters
Tests are the safety net for change. Weak coverage makes refactoring risky, hides regressions, and slows delivery.

### What the scanner should inspect
- Existence and organization of unit, integration, and end-to-end tests.
- Measured coverage (line and branch) from reports, if available; otherwise estimated test-to-source ratio.
- Coverage of critical paths: authentication, payments, data mutation, permissions, core business logic.
- Test quality: meaningful assertions, no skipped or commented-out tests, no flaky patterns, isolated and deterministic.
- Tests run in CI and block merges on failure.
- Test health: pass rate, run time, use of mocks versus real dependencies.

### Criteria
- **Pass**: Tests exist at multiple levels, critical paths are covered, coverage is roughly 70% or higher (or a documented equivalent), tests pass, and CI enforces them.
- **Needs Attention**: Tests exist but coverage is partial (roughly 30–70%), critical paths have gaps, CI does not enforce tests, or notable skipped/flaky tests exist.
- **Fail**: No automated tests, coverage below roughly 30%, critical paths untested, or the test suite is broken or consistently failing.
- **Not Assessed**: Tests could not be located or run, no coverage data is available, and the structure cannot be reliably judged. Missing coverage reports alone do not justify Pass; if tests visibly exist but cannot be evaluated, report Not Assessed.

---

## 3. Scalability — Critical (weight 3)

### Why it matters
Systems that cannot grow with load, data, or team size fail at the worst time and are expensive to re-architect under pressure.

### What the scanner should inspect
- Statelessness of services, session storage, and use of shared state or in-process caches.
- Horizontal scaling readiness: configuration via environment, no local-disk dependence, container/orchestration setup.
- Database design: indexing, query patterns, N+1 queries, unbounded queries, connection pooling, migration strategy, partitioning or sharding readiness.
- Asynchronous processing: queues, background jobs, backpressure, idempotency.
- Caching strategy and invalidation.
- Hard limits: pagination, rate limits, payload size limits, timeouts.
- Single points of failure and global locks.
- Any load-test results or capacity documentation.

### Criteria
- **Pass**: Services are stateless or state is externalized, queries are bounded and indexed, heavy work is asynchronous, limits are in place, and the design can scale horizontally without code changes.
- **Needs Attention**: Scaling is possible but with known bottlenecks, such as missing pagination in some endpoints, a few unindexed queries, limited caching, or no load testing.
- **Fail**: Design blocks scaling, such as in-memory session state on a multi-instance deployment, unbounded queries over growing tables, synchronous long-running work in request paths, hard-coded single-node assumptions, or single points of failure with no mitigation.
- **Not Assessed**: Architecture, data layer, or deployment configuration could not be examined. Absence of load data alone is not Not Assessed if code was inspected; absence of inspected code is.

---

## 4. Performance — High (weight 2)

### Why it matters
Slow software harms user experience, conversion, and infrastructure cost. Performance regressions are easy to introduce and hard to notice without measurement.

### What the scanner should inspect
- Algorithmic hot spots: nested loops over large data, repeated computation, blocking calls in async code.
- Database and network efficiency: N+1 queries, chatty APIs, missing batching, oversized payloads.
- Frontend: bundle size, code splitting, image and asset optimization, render-blocking resources, unnecessary re-renders.
- Caching, compression, and CDN use.
- Memory handling: leaks, large in-memory buffers, unbounded growth.
- Existing benchmarks, profiling data, performance budgets, and CI checks.

### Criteria
- **Pass**: No significant inefficiencies found, hot paths are reasonable, caching and compression are used appropriately, and performance is measured or budgeted.
- **Needs Attention**: Moderate inefficiencies such as some N+1 queries, large bundles, missing compression, or no performance measurement, none of which currently cause user-visible failure.
- **Fail**: Severe inefficiencies in critical paths, such as quadratic behavior on large inputs, blocking the event loop, memory leaks, multi-second response paths, or measured budgets exceeded.
- **Not Assessed**: No runtime data is available and the code paths that matter could not be reviewed. Static review of the code with no measurements may still support a Pass or Needs Attention, but the report must state that no measurements existed.

---

## 5. Error handling and reliability — High (weight 2)

### Why it matters
Systems fail constantly in small ways. Poor error handling turns small faults into outages, data corruption, or silent failures.

### What the scanner should inspect
- Consistent error handling: no swallowed exceptions, no empty catch blocks, meaningful error types and messages.
- Timeouts, retries with backoff, circuit breakers, and graceful degradation for external calls.
- Transactionality and data integrity: atomic operations, idempotency, safe partial-failure handling.
- Input validation at boundaries and safe defaults.
- Resource cleanup: connections, file handles, locks.
- Health checks, readiness/liveness probes, graceful shutdown.
- User-facing error behavior that does not leak internals.
- Backup, restore, and recovery procedures where relevant.

### Criteria
- **Pass**: Errors are handled consistently and explicitly, external calls have timeouts and retries, data operations are safe under failure, resources are cleaned up, and health checks exist.
- **Needs Attention**: Generally sound, but with gaps such as some swallowed errors, missing timeouts on certain calls, inconsistent patterns, or no graceful shutdown.
- **Fail**: Widespread swallowed or unhandled errors, no timeouts on external dependencies, non-atomic critical writes, crashes on predictable bad input, or error output leaking sensitive internals.
- **Not Assessed**: Runtime-critical code paths or integration points could not be reviewed.

---

## 6. Privacy and compliance readiness — Critical (weight 3)

### Why it matters
Mishandling personal or regulated data brings legal penalties, loss of customer trust, and blocked sales. Retrofitting privacy controls is far costlier than building them in.

This dimension assesses **readiness** only. The scanner does not certify legal compliance and must not claim to.

### What the scanner should inspect
- Inventory of personal and sensitive data collected, stored, and shared (PII, health, financial, children's data).
- Data minimization, purpose limitation, and retention/deletion policies and mechanisms.
- Support for data subject rights: access, export, correction, deletion.
- Consent capture and management; cookie and tracking behavior.
- Third-party processors and data transfers; data residency.
- Logging of personal data: PII in logs, analytics, error reports.
- Encryption and access control for sensitive fields; audit trails.
- Presence of privacy policy, data-processing documentation, and breach-response process.
- Applicable frameworks indicated by the project (for example GDPR, CCPA, HIPAA, SOC 2, PCI DSS) and evidence of alignment.

### Criteria
- **Pass**: Personal data flows are documented, minimized, and protected. Deletion/export and consent mechanisms exist where required. No PII in logs. Retention is defined. Evidence of alignment with applicable frameworks.
- **Needs Attention**: Basic protections exist, but gaps remain, such as incomplete documentation, partial deletion support, unclear retention, or undefined processors.
- **Fail**: Sensitive data stored or transmitted unprotected, PII in logs or third-party tools without basis, no deletion or consent mechanism where clearly required, or no awareness of regulated data being processed.
- **Not Assessed**: The scanner cannot determine what personal data is processed, or policies and data-flow artifacts are unavailable. If the application handles user data and the handling cannot be reviewed, report Not Assessed, never Pass. If the application demonstrably processes no personal data, Pass is allowed with that evidence stated.

---

## 7. Maintainability — Medium (weight 1)

### Why it matters
Maintainable code is cheaper to change, easier to onboard into, and less prone to defects. Poor maintainability compounds over time.

### What the scanner should inspect
- Structure and modularity: clear boundaries, cohesive modules, low coupling, no circular dependencies.
- Code complexity: very long functions or files, deep nesting, high cyclomatic complexity.
- Duplication and dead code.
- Naming, consistency, and adherence to a style guide; linters and formatters configured.
- Documentation: README, setup instructions, architecture notes, inline comments where needed.
- Type safety and static analysis.
- Technical-debt markers (TODO/FIXME density) and code churn hot spots.
- Build reproducibility and onboarding friction.

### Criteria
- **Pass**: Clear structure, reasonable complexity, enforced style and linting, adequate documentation, and low duplication.
- **Needs Attention**: Readable overall, but with some oversized modules, notable duplication, sparse documentation, or inconsistent conventions.
- **Fail**: Tangled architecture, pervasive very large functions/files, heavy duplication, no documentation or setup path, or code that cannot be built or understood without the original author.
- **Not Assessed**: Too little of the codebase was accessible to judge structure and quality.

---

## 8. Dependency health — High (weight 2)

### Why it matters
Third-party code is a large share of any application's attack surface and maintenance burden. Outdated, vulnerable, or abandoned dependencies cause security incidents, build breaks, and license problems.

### What the scanner should inspect
- Manifests and lockfiles: presence, consistency, and pinned or bounded versions.
- Known vulnerabilities in direct and transitive dependencies.
- Outdated packages, especially major versions behind and end-of-life runtimes or frameworks.
- Abandoned or unmaintained packages; unusual or typosquat-like names.
- License compatibility and restrictions.
- Unused or duplicated dependencies; dependency count and weight.
- Automated update tooling and supply-chain safeguards (for example update bots, integrity checks, provenance).

### Criteria
- **Pass**: Lockfiles present, no known high or critical vulnerabilities, dependencies reasonably current, licenses compatible, and updates automated or regularly performed.
- **Needs Attention**: Some outdated or unmaintained packages, low or moderate vulnerabilities, missing lockfile in part of the project, or no automated updates.
- **Fail**: Known high or critical vulnerabilities in used code, end-of-life runtime or framework, incompatible or unknown licenses in distributed code, no lockfile with unbounded versions, or suspicious packages.
- **Not Assessed**: No manifest could be found or parsed, or vulnerability and version data could not be retrieved (for example, no network access to advisory databases). State which data source was missing. A clean result from a partial check must not be reported as Pass.

---

## 9. Observability — High (weight 2)

### Why it matters
You cannot fix or operate what you cannot see. Good observability shortens incident detection and recovery and supports capacity and quality decisions.

### What the scanner should inspect
- Logging: structured, leveled, with correlation or request IDs, and free of secrets and unnecessary PII.
- Metrics: request rate, errors, latency, saturation, and key business metrics.
- Tracing across services and external calls.
- Error tracking and alerting, with defined thresholds and ownership.
- Health endpoints, dashboards, and SLO/SLI definitions.
- Runbooks and incident-response documentation.
- Audit logging for sensitive actions.

### Criteria
- **Pass**: Structured logging with correlation IDs, core metrics and error tracking in place, alerts defined for critical failures, and operational documentation available.
- **Needs Attention**: Basic logging exists, but metrics, tracing, or alerting are partial; logs are unstructured or inconsistent; no runbooks.
- **Fail**: No meaningful logging or monitoring, errors invisible in production, secrets or PII in logs, or no way to detect an outage.
- **Not Assessed**: Production configuration, monitoring setup, or deployment artifacts are inaccessible, so the scanner cannot tell whether observability exists outside the code. In-code logging alone does not establish Pass.

---

## Reporting Requirements

For every dimension the scanner output must include:

1. Status (Pass, Needs Attention, Fail, or Not Assessed).
2. Severity and weight.
3. Evidence: specific files, lines, configs, or tool outputs inspected.
4. Findings and recommended remediation, ordered by impact.
5. For Not Assessed: what was missing, why, and what is needed to assess it.

The summary must include the assessed score, coverage, overall rating, a list of all Fail results (Critical dimensions first), and a separate list of all Not Assessed dimensions.
