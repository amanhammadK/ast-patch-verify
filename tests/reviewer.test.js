import { jest } from "@jest/globals";

const mockCreate = jest.fn();

jest.unstable_mockModule("../src/llm.js", () => {
    const mockClient = {
        chat: { completions: { create: mockCreate } }
    };
    return {
        getLLMClient: jest.fn(() => mockClient),
        getModel: jest.fn(() => "gpt-4o-mini")
    };
});

const { reviewCode, batchReviewCode } = await import("../src/reviewer.js");

const sampleDiff = `@@ -10,7 +10,8 @@
 function getUser(id) {
-  const user = db.query("SELECT * FROM users WHERE id = " + id);
-  return user;
+  const user = db.query("SELECT * FROM users WHERE id = ?", [id]);
+  if (!user) return null;
+  return user;
 }
`;

describe("Code Reviewer", () => {
    afterEach(() => {
        jest.clearAllMocks();
    });

    it("reviews a code diff and returns structured results", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        overallScore: 65,
                        verdict: "Changes Requested",
                        issues: [
                            {
                                severity: "critical",
                                category: "security",
                                lineStart: 12,
                                lineEnd: 12,
                                message: "SQL injection vulnerability via string concatenation",
                                suggestion: "Use parameterized queries with ? placeholders"
                            },
                            {
                                severity: "minor",
                                category: "style",
                                lineStart: null,
                                lineEnd: null,
                                message: "Missing error handling for null case",
                                suggestion: "Add a null check after query"
                            }
                        ],
                        positives: ["Switching to parameterized query is good"],
                        summary: "Good improvement but SQL injection concern addressed partially.",
                        estimatedEffort: "low"
                    })
                }
            }]
        });

        const result = await reviewCode({
            diff: sampleDiff,
            filename: "src/user.js",
            language: "javascript",
            reviewStyle: "strict",
            focusAreas: ["security", "correctness"]
        });

        expect(result.overallScore).toBe(65);
        expect(result.verdict).toBe("Changes Requested");
        expect(result.issues).toHaveLength(2);
        expect(result.issues[0].severity).toBe("critical");
        expect(result.issues[0].category).toBe("security");
        expect(result.filename).toBe("src/user.js");
    });

    it("handles LLM returning empty content", async () => {
        mockCreate.mockResolvedValue({
            choices: [{ message: { content: null } }]
        });

        await expect(reviewCode({ diff: sampleDiff })).rejects.toThrow("LLM returned empty response");
    });

    it("handles malformed JSON from LLM", async () => {
        mockCreate.mockResolvedValue({
            choices: [{ message: { content: "not valid json" } }]
        });

        await expect(reviewCode({ diff: sampleDiff })).rejects.toThrow(SyntaxError);
    });

    it("handles API errors", async () => {
        mockCreate.mockRejectedValue(new Error("OpenAI API error: 429 Too Many Requests"));

        await expect(reviewCode({ diff: sampleDiff })).rejects.toThrow("Too Many Requests");
    });

    it("approves clean code", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        overallScore: 92,
                        verdict: "Approved",
                        issues: [],
                        positives: ["Clean implementation", "Good error handling", "Well-documented"],
                        summary: "Excellent code, ready to merge.",
                        estimatedEffort: "low"
                    })
                }
            }]
        });

        const result = await reviewCode({
            diff: "+console.log('hello');\n-console.log('goodbye');",
            filename: "hello.js"
        });

        expect(result.verdict).toBe("Approved");
        expect(result.overallScore).toBeGreaterThanOrEqual(90);
        expect(result.issues).toHaveLength(0);
    });

    it("processes batch review", async () => {
        mockCreate
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({ overallScore: 85, verdict: "Approved", issues: [], positives: ["Good"], summary: "OK", estimatedEffort: "low" })
                    }
                }]
            })
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({ overallScore: 30, verdict: "Blocked", issues: [{ severity: "critical", category: "security", lineStart: 1, lineEnd: 5, message: "Hardcoded secret", suggestion: "Use env var" }], positives: [], summary: "Security issue", estimatedEffort: "high" })
                    }
                }]
            });

        const result = await batchReviewCode({
            files: [
                { diff: "+// clean code", filename: "good.js" },
                { diff: "+const SECRET = '123';", filename: "bad.js" }
            ]
        });

        expect(result.totalFiles).toBe(2);
        expect(result.approved).toBe(1);
        expect(result.blocked).toBe(1);
        expect(result.totalIssues).toBe(1);
    });
});
