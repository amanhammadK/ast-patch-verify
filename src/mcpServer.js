import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { CallToolRequestSchema, ListToolsRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import { reviewCodeSchema, reviewPRSchema, reviewBatchSchema } from "./schemas.js";
import { reviewCode, reviewPR, batchReviewCode } from "./reviewer.js";

export const SERVER_NAME = "code-review-agent";
export const SERVER_VERSION = "2.0.0";

export const TOOL_DEFINITIONS = [
    {
        name: "review_code",
        description: "Review a code diff/patch using AI — returns overall score (0-100), verdict, detailed issues with severity/category/line numbers, positives, and summary.",
        inputSchema: {
            type: "object",
            properties: {
                diff: { type: "string", description: "Git diff or code patch to review" },
                filename: { type: "string", description: "Name of the file being reviewed" },
                language: { type: "string", description: "Programming language (auto-detected if omitted)" },
                reviewStyle: { type: "string", enum: ["conservative", "balanced", "strict"], description: "Review strictness (default: balanced)" },
                focusAreas: {
                    type: "array", items: { type: "string", enum: ["security", "performance", "correctness", "style", "maintainability", "documentation"] },
                    description: "Specific areas to focus on"
                }
            },
            required: ["diff"]
        }
    },
    {
        name: "review_pr",
        description: "Review a GitHub Pull Request by number — fetches the diff from GitHub API then analyzes it with AI. Requires GITHUB_TOKEN env var.",
        inputSchema: {
            type: "object",
            properties: {
                repoOwner: { type: "string", description: "GitHub repository owner (user or org)" },
                repoName: { type: "string", description: "GitHub repository name" },
                prNumber: { type: "number", description: "Pull request number" },
                reviewStyle: { type: "string", enum: ["conservative", "balanced", "strict"] },
                focusAreas: { type: "array", items: { type: "string" } }
            },
            required: ["repoOwner", "repoName", "prNumber"]
        }
    },
    {
        name: "review_batch",
        description: "Review multiple code diffs in batch. Returns summary statistics plus per-file reviews.",
        inputSchema: {
            type: "object",
            properties: {
                files: {
                    type: "array",
                    items: { type: "object" },
                    description: "Array of files (each with diff, optional filename/language)"
                },
                batchId: { type: "string" },
                reviewStyle: { type: "string", enum: ["conservative", "balanced", "strict"] },
                focusAreas: { type: "array", items: { type: "string" } }
            },
            required: ["files"]
        }
    }
];

export function createServer() {
    return new Server(
        { name: SERVER_NAME, version: SERVER_VERSION },
        { capabilities: { tools: {} } }
    );
}

export async function handleToolCall(name, args) {
    if (name === "review_code") {
        const parsed = reviewCodeSchema.parse(args);
        return await reviewCode(parsed);
    }

    if (name === "review_pr") {
        const parsed = reviewPRSchema.parse(args);
        return await reviewPR(parsed);
    }

    if (name === "review_batch") {
        const parsed = reviewBatchSchema.parse(args);
        return await batchReviewCode(parsed);
    }

    throw new Error(`Unknown tool: ${name}`);
}

export function setupServer() {
    const server = createServer();

    server.setRequestHandler(ListToolsRequestSchema, async () => ({
        tools: TOOL_DEFINITIONS
    }));

    server.setRequestHandler(CallToolRequestSchema, async (request) => {
        try {
            const { name, arguments: args } = request.params;
            const result = await handleToolCall(name, args);
            return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
        } catch (error) {
            if (error.name === "ZodError") {
                throw new Error(`Validation Error: ${error.message}`, { cause: error });
            }
            throw error;
        }
    });

    return server;
}

export async function testToolCall(name, args) {
    const result = await handleToolCall(name, args);
    return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
}
