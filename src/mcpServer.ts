import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { z } from "zod";
import { searchCode, searchIssues, getRepo, getFile, listFiles } from "./tools/search.js";

export const server = new Server(
  { name: "code-search-mcp", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler("list_tools", async () => ({
  tools: [
    {
      name: "search_code",
      description: "Search code across GitHub repositories",
      inputSchema: {
        type: "object",
        properties: {
          query: { type: "string" },
          org: { type: "string" },
          repo: { type: "string" },
          page: { type: "number", default: 1 },
          perPage: { type: "number", default: 10 },
        },
        required: ["query"],
      },
    },
    {
      name: "search_issues",
      description: "Search issues and PRs on GitHub",
      inputSchema: {
        type: "object",
        properties: {
          query: { type: "string" },
          org: { type: "string" },
          repo: { type: "string" },
          page: { type: "number", default: 1 },
          perPage: { type: "number", default: 10 },
        },
        required: ["query"],
      },
    },
    {
      name: "get_repo",
      description: "Get repository information",
      inputSchema: {
        type: "object",
        properties: {
          owner: { type: "string" },
          name: { type: "string" },
        },
        required: ["owner", "name"],
      },
    },
    {
      name: "get_file",
      description: "Get a file from a repository",
      inputSchema: {
        type: "object",
        properties: {
          owner: { type: "string" },
          name: { type: "string" },
          path: { type: "string" },
          ref: { type: "string" },
        },
        required: ["owner", "name", "path"],
      },
    },
    {
      name: "list_files",
      description: "List files in a repository directory",
      inputSchema: {
        type: "object",
        properties: {
          owner: { type: "string" },
          name: { type: "string" },
          path: { type: "string" },
          ref: { type: "string" },
        },
        required: ["owner", "name"],
      },
    },
  ],
}));

server.setRequestHandler("call_tool", async (request) => {
  const { name, arguments: args } = request.params;
  switch (name) {
    case "search_code":
      return { content: [{ type: "text", text: JSON.stringify(await searchCode(args.query, args.org, args.repo, args.page, args.perPage), null, 2) }] };
    case "search_issues":
      return { content: [{ type: "text", text: JSON.stringify(await searchIssues(args.query, args.org, args.repo, args.page, args.perPage), null, 2) }] };
    case "get_repo":
      return { content: [{ type: "text", text: JSON.stringify(await getRepo(args.owner, args.name), null, 2) }] };
    case "get_file":
      return { content: [{ type: "text", text: JSON.stringify(await getFile(args.owner, args.name, args.path, args.ref), null, 2) }] };
    case "list_files":
      return { content: [{ type: "text", text: JSON.stringify(await listFiles(args.owner, args.name, args.path, args.ref), null, 2) }] };
    default:
      throw new Error("Unknown tool");
  }
});
