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

const { testToolCall, TOOL_DEFINITIONS } = await import("../src/mcpServer.js");

const sampleDiff = "@@ -1,3 +1,4 @@\n function hello() {\n-  return 'world';\n+  return 'hello world';\n }";

describe("Code Review MCP Server", () => {
    afterEach(() => {
        jest.clearAllMocks();
    });

    it("lists available tools", () => {
        expect(TOOL_DEFINITIONS).toHaveLength(3);
        expect(TOOL_DEFINITIONS[0].name).toBe("review_code");
        expect(TOOL_DEFINITIONS[1].name).toBe("review_pr");
        expect(TOOL_DEFINITIONS[2].name).toBe("review_batch");
    });

    it("calls review_code with valid args", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        overallScore: 78,
                        verdict: "Changes Requested",
                        issues: [{ severity: "major", category: "correctness", lineStart: 2, lineEnd: 2, message: "Off-by-one error", suggestion: "Use <= instead of <" }],
                        positives: ["Clean function"],
                        summary: "Minor issue, otherwise fine.",
                        estimatedEffort: "low"
                    })
                }
            }]
        });

        const response = await testToolCall("review_code", {
            diff: sampleDiff,
            filename: "hello.js",
            language: "javascript",
            reviewStyle: "balanced"
        });

        expect(response.content[0].type).toBe("text");
        const data = JSON.parse(response.content[0].text);
        expect(data.overallScore).toBe(78);
        expect(data.issues).toHaveLength(1);
    });

    it("rejects review_code with short diff", async () => {
        await expect(testToolCall("review_code", {
            diff: "Hi"
        })).rejects.toThrow(/at least 10/);
    });

    it("rejects unknown tool", async () => {
        await expect(testToolCall("unknown_tool", {})).rejects.toThrow("Unknown tool");
    });

    it("rejects review_pr without GITHUB_TOKEN", async () => {
        const origToken = process.env.GITHUB_TOKEN;
        delete process.env.GITHUB_TOKEN;

        await expect(testToolCall("review_pr", {
            repoOwner: "test", repoName: "test", prNumber: 1
        })).rejects.toThrow("GITHUB_TOKEN");

        if (origToken) process.env.GITHUB_TOKEN = origToken;
    });

    it("calls review_batch with valid args", async () => {
        mockCreate.mockResolvedValueOnce({
            choices: [{
                message: {
                    content: JSON.stringify({ overallScore: 92, verdict: "Approved", issues: [], positives: ["Clean"], summary: "Great", estimatedEffort: "low" })
                }
            }]
        });

        const response = await testToolCall("review_batch", {
            files: [{ diff: sampleDiff, filename: "hello.js" }]
        });

        const data = JSON.parse(response.content[0].text);
        expect(data.totalFiles).toBe(1);
        expect(data.approved).toBe(1);
    });
});
