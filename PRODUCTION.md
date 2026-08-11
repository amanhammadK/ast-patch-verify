# code-review-agent

AI agent for automated code review on GitHub pull requests

## Quick Start

```bash
npm install
cp .env.example .env
# Edit .env with your credentials
npm run dev
```

## Environment Variables

| Variable | Required |
|----------|----------|
| `GITHUB_TOKEN` | Required |
| `OPENAI_API_KEY` | Required |

Copy `.env.example` to `.env` and fill in values.


## Tools

- **review_pr** — Review a PR for code quality issues
- **list_recent_prs** — List recent PRs in a repository

## Docker

```bash
docker build -t code-review-agent .
docker run -p 8080:8080 --env-file .env code-review-agent
```

## Health Check

```bash
curl http://localhost:8080/health
```

## API

Connect via MCP protocol:
- **SSE endpoint:** `http://localhost:8080/sse`
- **Message endpoint:** `http://localhost:8080/message`

## License

MIT
