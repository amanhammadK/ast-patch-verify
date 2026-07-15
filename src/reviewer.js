import { getLLMClient, getModel } from "./llm.js";

const SYSTEM_PROMPT = `You are an expert senior software engineer conducting a thorough code review.

Analyze the code diff for:
1. **Correctness** — logic bugs, edge cases, null safety, race conditions
2. **Security** — injection risks, auth issues, data exposure, unsafe deserialization
3. **Performance** — N+1 queries, memory leaks, unnecessary allocations, async bottlenecks
4. **Maintainability** — code complexity, duplication, naming, modularity
5. **Style & Standards** — consistency with language idioms, formatting

Return a JSON object with EXACTLY these fields:
{
  "overallScore": <integer 0-100>,
  "verdict": "Approved" | "Changes Requested" | "Blocked",
  "issues": [
    {
      "severity": "critical" | "major" | "minor" | "nitpick",
      "category": "correctness" | "security" | "performance" | "maintainability" | "style",
      "lineStart": <integer or null>,
      "lineEnd": <integer or null>,
      "message": "<clear description of the issue>",
      "suggestion": "<specific code suggestion for fix>"
    }
  ],
  "positives": ["<what was done well>", ...],
  "summary": "<concise overall review summary>",
  "estimatedEffort": "low" | "medium" | "high"
}

Severity guide:
- critical: will cause bugs or security vulnerabilities in production
- major: significant quality concern, should be addressed before merge
- minor: could be improved, not blocking
- nitpick: personal preference, optional`;

function buildContext(args) {
    const lines = [`Review Style: ${args.reviewStyle || "balanced"}`];
    if (args.filename) lines.push(`File: ${args.filename}`);
    if (args.language) lines.push(`Language: ${args.language}`);
    if (args.focusAreas?.length) lines.push(`Focus Areas: ${args.focusAreas.join(", ")}`);
    lines.push("---");
    lines.push("CODE DIFF:");
    lines.push(args.diff);
    return lines.join("\n");
}

export async function reviewCode(args) {
    const client = getLLMClient();
    const modelName = getModel();

    const context = buildContext(args);

    const response = await client.chat.completions.create({
        model: modelName,
        messages: [
            { role: "system", content: SYSTEM_PROMPT },
            { role: "user", content: `Review this code diff:\n\n${context}` }
        ],
        response_format: { type: "json_object" },
        temperature: 0.1,
        max_tokens: 3000
    });

    const content = response.choices[0]?.message?.content;
    if (!content) throw new Error("LLM returned empty response");

    const result = JSON.parse(content);

    return {
        overallScore: result.overallScore,
        verdict: result.verdict,
        issues: (result.issues || []).map(issue => ({
            severity: issue.severity,
            category: issue.category,
            lineStart: issue.lineStart ?? null,
            lineEnd: issue.lineEnd ?? null,
            message: issue.message,
            suggestion: issue.suggestion || ""
        })),
        positives: result.positives || [],
        summary: result.summary || "",
        estimatedEffort: result.estimatedEffort || "medium",
        filename: args.filename || "",
        reviewedAt: new Date().toISOString()
    };
}

export async function batchReviewCode(args) {
    const results = [];
    for (const file of args.files) {
        const result = await reviewCode({
            diff: file.diff,
            filename: file.filename,
            language: file.language,
            reviewStyle: args.reviewStyle,
            focusAreas: args.focusAreas
        });
        results.push(result);
    }
    return {
        batchId: args.batchId || `batch_${Date.now()}`,
        totalFiles: results.length,
        approved: results.filter(r => r.verdict === "Approved").length,
        changesRequested: results.filter(r => r.verdict === "Changes Requested").length,
        blocked: results.filter(r => r.verdict === "Blocked").length,
        totalIssues: results.reduce((sum, r) => sum + r.issues.length, 0),
        results
    };
}

export async function reviewPR(args) {
    const token = process.env.GITHUB_TOKEN;
    if (!token) throw new Error("GITHUB_TOKEN environment variable is required for PR review");

    const url = `https://api.github.com/repos/${args.repoOwner}/${args.repoName}/pulls/${args.prNumber}`;
    const headers = {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github.v3.diff",
        "User-Agent": "code-review-agent"
    };

    const diffResponse = await fetch(url, { headers });
    if (!diffResponse.ok) {
        throw new Error(`GitHub API error: ${diffResponse.status} ${diffResponse.statusText}`);
    }

    const diff = await diffResponse.text();

    return await reviewCode({
        diff,
        reviewStyle: args.reviewStyle,
        focusAreas: args.focusAreas,
        filename: `${args.repoOwner}/${args.repoName}#${args.prNumber}`
    });
}
