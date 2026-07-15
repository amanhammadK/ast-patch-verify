# Code Review Agent

**LLM-powered code review MCP server** — automated code review with AI-driven analysis of diffs, patches, and GitHub pull requests. Identifies bugs, security vulnerabilities, performance issues, and style problems with severity classification and code suggestions.

Sellable as a standalone MCP agent or integrated into CI/CD and development workflows on [nxm.io](https://nxm.io). Supports OpenAI and any LLM backend via LiteLLM proxy.

---

## What It Does

| Capability | Description |
|-----------|-------------|
| Diff Review | Analyze any git diff or code patch for issues |
| PR Review | Fetch and review GitHub pull requests by number (requires GITHUB_TOKEN) |
| Batch Review | Review multiple files in a single call with summary statistics |
| Issue Detection | 5 categories: correctness, security, performance, maintainability, style |
| Severity Grading | Each issue graded: critical, major, minor, or nitpick |
| Line-Level Annotations | Reports exact line numbers for each issue |
| Code Suggestions | Provides specific, actionable fix suggestions |
| Verdict | Overall assessment: Approved, Changes Requested, or Blocked |
| Effort Estimation | Estimated fix effort: low, medium, or high |

---

## Architecture

```
User/MCP Client
      |
      v
   MCP Server (stdio)
      |
      v
   Handler (handleToolCall) ── Zod validation
      |
      +── review_code ───────────────── Reviewer (reviewCode) ── OpenAI SDK / LiteLLM
      +── review_pr ─── GitHub API ──┬─ fetch diff
      |                              └─ reviewCode(diff) ── OpenAI SDK / LiteLLM
      +── review_batch ────────────── Batch loop over files
```

Review dimensions:
1. **Correctness** — logic bugs, edge cases, null safety, race conditions
2. **Security** — injection risks, auth issues, data exposure, unsafe deserialization
3. **Performance** — N+1 queries, memory leaks, unnecessary allocations, async bottlenecks
4. **Maintainability** — code complexity, duplication, naming, modularity
5. **Style & Standards** — consistency with language idioms, formatting

---

## Tools

### 1. `review_code`

Review a code diff or patch.

**Input:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `diff` | string | yes | Git diff or code patch (min 10 chars) |
| `filename` | string | no | File name being reviewed |
| `language` | string | no | Programming language (auto-detected if omitted) |
| `reviewStyle` | enum | no | `conservative`, `balanced` (default), or `strict` |
| `focusAreas` | string[] | no | Focus on specific areas: `security`, `performance`, `correctness`, `style`, `maintainability`, `documentation` |

**Output:**

```json
{
  "overallScore": 65,
  "verdict": "Changes Requested",
  "issues": [
    {
      "severity": "critical",
      "category": "security",
      "lineStart": 12,
      "lineEnd": 12,
      "message": "SQL injection vulnerability via string concatenation",
      "suggestion": "Use parameterized queries with ? placeholders"
    },
    {
      "severity": "minor",
      "category": "style",
      "lineStart": null,
      "lineEnd": null,
      "message": "Missing error handling for null case",
      "suggestion": "Add a null check after query"
    }
  ],
  "positives": ["Switching to parameterized query is good"],
  "summary": "Good improvement but SQL injection concern addressed partially.",
  "estimatedEffort": "low",
  "filename": "src/user.js",
  "reviewedAt": "2026-07-15T10:30:00Z"
}
```

### 2. `review_pr`

Review a GitHub pull request. Fetches the diff from GitHub API, then runs AI analysis.

**Input:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `repoOwner` | string | yes | GitHub repo owner (user or org) |
| `repoName` | string | yes | GitHub repository name |
| `prNumber` | number | yes | Pull request number |
| `reviewStyle` | enum | no | `conservative`, `balanced`, `strict` |
| `focusAreas` | string[] | no | Focus areas |

Requires `GITHUB_TOKEN` environment variable.

### 3. `review_batch`

Review multiple files (up to 50) in a single call.

**Output:**

```json
{
  "batchId": "batch_1712345678901",
  "totalFiles": 10,
  "approved": 6,
  "changesRequested": 3,
  "blocked": 1,
  "totalIssues": 24,
  "results": [ /* per-file reviews */ ]
}
```

---

## Installation

### Prerequisites

- Node.js 18+
- An OpenAI API key (or LiteLLM proxy URL)
- GitHub token (optional, only needed for `review_pr`)

### Setup

```bash
git clone https://github.com/amanhammadK/code-review-agent.git
cd code-review-agent
npm install
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
npm start
```

---

## Configuration

| Env Variable | Required | Default | Description |
|-------------|----------|---------|-------------|
| `OPENAI_API_KEY` | Yes* | — | OpenAI API key |
| `LITELLM_BASE_URL` | No | — | LiteLLM proxy URL |
| `LITELLM_API_KEY` | No* | — | LiteLLM API key |
| `LLM_MODEL` | No | `gpt-4o-mini` | Model name |
| `GITHUB_TOKEN` | For PR review | — | GitHub personal access token |

---

## Severity Guide

| Severity | Meaning |
|----------|---------|
| **critical** | Will cause bugs or security vulnerabilities in production |
| **major** | Significant quality concern, should be addressed before merge |
| **minor** | Could be improved, not blocking |
| **nitpick** | Personal preference, optional |

---

## Use Cases

- **CI/CD pipelines** — Add automated code review on every PR
- **Open source maintainers** — Screen community contributions faster
- **Engineering teams** — Catch issues before they reach production
- **Code audit firms** — Scale code review capacity
- **Freelance developers** — Self-review before submitting work

---

## Pricing

Suggested marketplace price: **$45 - $100** (one-time or subscription via nxm.io)

---

## License

MIT
