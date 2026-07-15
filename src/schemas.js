import { z } from "zod";

export const reviewCodeSchema = z.object({
    diff: z.string().min(10, "Code diff must be at least 10 characters").describe("Git diff or code patch to review"),
    filename: z.string().optional().describe("Name of the file being reviewed"),
    language: z.string().optional().describe("Programming language (auto-detected if not provided)"),
    reviewStyle: z.enum(["conservative", "balanced", "strict"]).optional().default("balanced").describe("Review strictness level"),
    focusAreas: z.array(z.enum(["security", "performance", "correctness", "style", "maintainability", "documentation"])).optional().describe("Specific areas to focus the review on")
});

export const reviewPRSchema = z.object({
    repoOwner: z.string().describe("GitHub repository owner"),
    repoName: z.string().describe("GitHub repository name"),
    prNumber: z.number().int().positive().describe("Pull request number"),
    reviewStyle: z.enum(["conservative", "balanced", "strict"]).optional().default("balanced"),
    focusAreas: z.array(z.enum(["security", "performance", "correctness", "style", "maintainability", "documentation"])).optional()
});

export const reviewBatchSchema = z.object({
    files: z.array(z.object({
        diff: z.string().min(10),
        filename: z.string().optional(),
        language: z.string().optional()
    })).min(1).max(50),
    batchId: z.string().optional(),
    reviewStyle: z.enum(["conservative", "balanced", "strict"]).optional().default("balanced"),
    focusAreas: z.array(z.enum(["security", "performance", "correctness", "style", "maintainability", "documentation"])).optional()
});
