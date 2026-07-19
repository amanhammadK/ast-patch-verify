import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { z } from "zod";
import { run } from "./agent.js";

export const server = new Server(
  { name: "code-review-agent", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler("list_tools", async () => ({
  tools: [
    {
      name: "review_diff",
      description: "Review a git diff and report issues with severity and suggestions",
      inputSchema: {
        type: "object",
        properties: {
          diff: { type: "string", description: "The git diff or patch to review" },
          focus: { type: "string", description: "Optional focus: security, performance, readability" },
        },
        required: ["diff"],
      },
    },
  ],
}));

server.setRequestHandler("call_tool", async (request) => {
  const { name, arguments: args } = request.params;
  if (name === "review_diff") {
    const result = await run(args);
    return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
  }
  throw new Error("Unknown tool");
});
