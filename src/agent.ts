import { chat, extractJSON, isConfigured } from "./llm.js";
export interface ReviewIssue {
  file?: string;
  line?: number;
  severity: "critical" | "warning" | "info";
  message: string;
  suggestion?: string;
}

export async function review(diff: string, focus?: string): Promise<ReviewIssue[]> {
  const system = "You are a senior code reviewer. Find real bugs, security and performance issues.";
  const user = `Diff:\n${diff}\n\nFocus: ${focus || "general"}. Return a JSON array of issues with file, line, severity, message, suggestion.`;
  return extractJSON<ReviewIssue[]>(system, user);
}

export async function run(args: any): Promise<any> {
  const issues = await review(args.diff, args.focus);
  const counts = issues.reduce((a: any, i) => { a[i.severity] = (a[i.severity] || 0) + 1; return a; }, {});
  return { configured: isConfigured(), issueCount: issues.length, counts, issues };
}
