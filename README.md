# Code Search MCP

A Model Context Protocol server that gives agents GitHub-native code intelligence via `@octokit/rest`: search code, search issues/PRs, inspect repositories and read files — all authenticated as a GitHub App or PAT.

## Why this exists

An agent answering "where is the auth middleware?" or "who last touched the billing module?" needs to query GitHub directly. This server exposes that as tools instead of shelling out to the `gh` CLI.

## Install

```bash
npm install
```

## Configure

```env
GITHUB_TOKEN=ghp_your_token
PORT=8080
```

A token with `repo` and `read:org` scopes covers most searches.

## Run

```bash
npm run build
npm start
```

SSE endpoint: `http://localhost:8080/sse`.

## Tools

| Tool | Purpose |
|------|---------|
| `search_code` | Code search across org/repo, paginated |
| `search_issues` | Issues & PRs with labels |
| `get_repo` | Repo metadata (stars, language, topics) |
| `get_file` | Read a file's decoded contents |
| `list_files` | List a directory tree |

## Example

```json
{
  "tool": "search_code",
  "arguments": { "query": "function authenticate", "org": "acme", "perPage": 5 }
}
```
