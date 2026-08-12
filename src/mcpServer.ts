import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import {
  smartSearch, searchCode, searchIssues, getRepo, getFile, listFiles,
  analyzeQuality, detectVulnerabilities, findPatterns, findAntiPatterns,
  generateDocs, analyzeQuality as analyzeQualityContent,
  detectVulnerabilities as detectVulnerabilitiesContent,
  findPatterns as findPatternsContent,
  generateDocs as generateDocsContent,
} from "./tools/search.js";

export const server = new Server(
  { name: "code-search-mcp", version: "2.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler("list_tools", async () => ({
  tools: [
    {
      name: "smart_search",
      description: "Search code with context enrichment: finds matches, shows enclosing function/class, imports, and ranks by relevance score",
      inputSchema: {
        type: "object",
        properties: {
          query: { type: "string", description: "Search query" },
          org: { type: "string", description: "GitHub organization" },
          repo: { type: "string", description: "Repository name (requires org)" },
          page: { type: "number", default: 1 },
          perPage: { type: "number", default: 10 },
        },
        required: ["query"],
      },
    },
    {
      name: "analyze_quality",
      description: "Analyze code quality: long functions, deep nesting, magic numbers, TODO/FIXME/HACK comments, console.log, unused imports, complex conditionals. Returns quality score 0-100.",
      inputSchema: {
        type: "object",
        properties: {
          content: { type: "string", description: "Source code content to analyze" },
          filePath: { type: "string", description: "Path to the file for labeling results" },
        },
        required: ["content", "filePath"],
      },
    },
    {
      name: "detect_vulnerabilities",
      description: "Scan for security vulnerabilities: SQL injection, XSS, hardcoded secrets, insecure crypto, path traversal, command injection, prototype pollution",
      inputSchema: {
        type: "object",
        properties: {
          content: { type: "string", description: "Source code content to scan" },
          filePath: { type: "string", description: "Path to the file for labeling results" },
        },
        required: ["content", "filePath"],
      },
    },
    {
      name: "find_patterns",
      description: "Find code patterns across a codebase: detect anti-patterns (god classes, shotgun surgery, feature envy), search for regex patterns",
      inputSchema: {
        type: "object",
        properties: {
          content: { type: "string", description: "Source code content to scan" },
          filePath: { type: "string", description: "Path to the file for labeling results" },
          pattern: { type: "string", description: "Regex pattern to search for (optional, omit for anti-pattern analysis)" },
        },
        required: ["content", "filePath"],
      },
    },
    {
      name: "generate_docs",
      description: "Parse code and generate documentation: function signatures, parameter descriptions, return types, complexity estimates, class method listings",
      inputSchema: {
        type: "object",
        properties: {
          content: { type: "string", description: "Source code to document" },
          filePath: { type: "string", description: "Path to the file for labeling results" },
        },
        required: ["content", "filePath"],
      },
    },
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
    case "smart_search":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await smartSearch(args.query, args.org, args.repo, args.page, args.perPage), null, 2),
        }],
      };

    case "analyze_quality":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(analyzeQualityContent(args.content, args.filePath), null, 2),
        }],
      };

    case "detect_vulnerabilities":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(detectVulnerabilitiesContent(args.content, args.filePath), null, 2),
        }],
      };

    case "find_patterns": {
      if (args.pattern) {
        return {
          content: [{
            type: "text",
            text: JSON.stringify(findPatternsContent(args.content, args.filePath, args.pattern), null, 2),
          }],
        };
      }
      return {
        content: [{
          type: "text",
          text: JSON.stringify(findAntiPatterns(args.content, args.filePath), null, 2),
        }],
      };
    }

    case "generate_docs":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(generateDocsContent(args.content, args.filePath), null, 2),
        }],
      };

    case "search_code":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await searchCode(args.query, args.org, args.repo, args.page, args.perPage), null, 2),
        }],
      };

    case "search_issues":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await searchIssues(args.query, args.org, args.repo, args.page, args.perPage), null, 2),
        }],
      };

    case "get_repo":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await getRepo(args.owner, args.name), null, 2),
        }],
      };

    case "get_file":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await getFile(args.owner, args.name, args.path, args.ref), null, 2),
        }],
      };

    case "list_files":
      return {
        content: [{
          type: "text",
          text: JSON.stringify(await listFiles(args.owner, args.name, args.path, args.ref), null, 2),
        }],
      };

    default:
      throw new Error("Unknown tool");
  }
});