export async function searchCode(query: string, repo?: string, maxResults = 10): Promise<any[]> {
  const results = [{ file: "example.ts", line: 1, match: `Found: ${query}`, repo: repo || "local" }];
  return results.slice(0, maxResults);
}

export async function getFileContent(path: string, repo?: string): Promise<string> {
  return `// Content of ${path} from ${repo || "local"}\nexport const greeting = "hello";\n`;
}

export async function listFiles(path: string, repo?: string): Promise<string[]> {
  return ["src/index.ts", "src/mcpServer.ts", "src/tools/search.ts", "tests/search.test.ts"];
}
