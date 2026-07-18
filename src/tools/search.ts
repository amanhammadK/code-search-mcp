import { Octokit } from "@octokit/rest";

function getClient(): Octokit {
  const token = process.env.GITHUB_TOKEN;
  if (!token) throw new Error("GITHUB_TOKEN environment variable is required");
  return new Octokit({ auth: token });
}

export interface CodeResult {
  name: string; path: string; repository: string;
  url: string; sha: string;
}

export async function searchCode(
  query: string, org?: string, repo?: string, page = 1, perPage = 10
): Promise<CodeResult[]> {
  const octokit = getClient();
  let q = query;
  if (org) q += " org:" + org;
  if (repo && org) q += " repo:" + org + "/" + repo;
  const result = await octokit.rest.search.code({ q, per_page: perPage, page });
  return result.data.items.map((item) => ({
    name: item.name, path: item.path,
    repository: item.repository.full_name, url: item.html_url, sha: item.sha,
  }));
}

export interface IssueResult {
  number: number; title: string; state: string;
  url: string; createdAt: string; updatedAt: string;
  labels: string[];
}

export async function searchIssues(
  query: string, org?: string, repo?: string, page = 1, perPage = 10
): Promise<IssueResult[]> {
  const octokit = getClient();
  let q = query;
  if (org) q += " org:" + org;
  if (repo && org) q += " repo:" + org + "/" + repo;
  const result = await octokit.rest.search.issuesAndPullRequests({ q, per_page: perPage, page });
  return result.data.items.map((item) => ({
    number: item.number, title: item.title, state: item.state,
    url: item.html_url, createdAt: item.created_at, updatedAt: item.updated_at,
    labels: item.labels.map((l) => l.name),
  }));
}

export interface RepoInfo {
  fullName: string; description: string | null;
  stars: number; forks: number; language: string | null;
  topics: string[]; defaultBranch: string;
}

export async function getRepo(owner: string, name: string): Promise<RepoInfo | null> {
  try {
    const octokit = getClient();
    const result = await octokit.rest.repos.get({ owner, repo: name });
    const r = result.data;
    return {
      fullName: r.full_name, description: r.description,
      stars: r.stargazers_count, forks: r.forks_count,
      language: r.language, topics: r.topics,
      defaultBranch: r.default_branch,
    };
  } catch { return null; }
}

export interface FileResult {
  name: string; path: string; type: "file" | "dir";
  size: number; content?: string;
}

export async function getFile(
  owner: string, name: string, path: string, ref?: string
): Promise<FileResult | null> {
  try {
    const octokit = getClient();
    const result = await octokit.rest.repos.getContent({ owner, repo: name, path, ref });
    if (Array.isArray(result.data)) return null;
    const r = result.data;
    const content = r.encoding === "base64" ? Buffer.from(r.content, "base64").toString("utf-8") : r.content;
    return { name: r.name, path: r.path, type: "file", size: r.size, content };
  } catch { return null; }
}

export async function listFiles(
  owner: string, name: string, path = "", ref?: string
): Promise<FileResult[]> {
  try {
    const octokit = getClient();
    const result = await octokit.rest.repos.getContent({ owner, repo: name, path, ref });
    if (!Array.isArray(result.data)) return [];
    return result.data.map((r) => ({ name: r.name, path: r.path, type: r.type, size: r.size }));
  } catch { return []; }
}
