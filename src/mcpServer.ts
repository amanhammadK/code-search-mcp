import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { z } from "zod";
import { searchCode, getFileContent, listFiles } from "./tools/search.js";

const server = new Server({ name: "code-search-mcp", version: "1.0.0" }, { capabilities: { tools: {} } });

server.setRequestHandler("tools/list", async () => ({
  tools: [
    { name: "search_code", description: "Search code in a repository", inputSchema: { type: "object", properties: { query: { type: "string" }, repo: { type: "string" }, maxResults: { type: "number" } }, required: ["query"] } },
    { name: "get_file", description: "Get file content from a repository", inputSchema: { type: "object", properties: { path: { type: "string" }, repo: { type: "string" } }, required: ["path"] } },
    { name: "list_files", description: "List files in a repository directory", inputSchema: { type: "object", properties: { path: { type: "string" }, repo: { type: "string" } }, required: ["path"] } },
  ]
}));

server.setRequestHandler("tools/call", async (req) => {
  const { name, arguments: args } = req.params;
  switch (name) {
    case "search_code": return { content: [{ type: "text", text: JSON.stringify(await searchCode(args.query, args.repo, args.maxResults)) }] };
    case "get_file": return { content: [{ type: "text", text: await getFileContent(args.path, args.repo) }] };
    case "list_files": return { content: [{ type: "text", text: JSON.stringify(await listFiles(args.path, args.repo)) }] };
    default: throw new Error(`Unknown tool: ${name}`);
  }
});

export { server };
