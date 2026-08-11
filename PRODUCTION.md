# code-search-mcp

MCP server for GitHub code and repository search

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

Copy `.env.example` to `.env` and fill in values.


## Tools

- **search_code** — Search code across GitHub
- **get_repo** — Get repository details
- **get_file** — Read a file from a repository

## Docker

```bash
docker build -t code-search-mcp .
docker run -p 8080:8080 --env-file .env code-search-mcp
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
