import { Octokit } from "@octokit/rest";

function getClient(): Octokit {
  const token = process.env.GITHUB_TOKEN;
  if (!token) throw new Error("GITHUB_TOKEN environment variable is required");
  return new Octokit({ auth: token });
}

export interface CodeResult {
  name: string; path: string; repository: string;
  url: string; sha: string;
  context?: {
    enclosingFunction?: string;
    enclosingClass?: string;
    imports?: string[];
    relatedFiles?: string[];
    relevanceScore: number;
  };
}

function calculateRelevance(query: string, content: string, filePath: string): number {
  const q = query.toLowerCase();
  const c = content.toLowerCase();
  const f = filePath.toLowerCase();
  let score = 0;
  if (c.includes(q)) score += 50;
  else if (q.split(/\s+/).every(w => c.includes(w))) score += 35;
  else if (q.split(/\s+/).some(w => c.includes(w))) score += 15;
  const basename = f.split('/').pop() || '';
  if (basename.includes(q)) score += 30;
  else if (q.split(/\s+/).some(w => basename.includes(w))) score += 15;
  return Math.min(score, 100);
}

function extractEnclosingContext(content: string, matchLine: number): {
  enclosingFunction?: string;
  enclosingClass?: string;
} {
  const lines = content.split('\n');
  let enclosingFunction: string | undefined;
  let enclosingClass: string | undefined;
  for (let i = matchLine; i >= 0; i--) {
    const line = lines[i].trim();
    if (!enclosingFunction) {
      const fnMatch = line.match(/(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(|(\w+)\s*:\s*(?:async\s*)?\()/);
      if (fnMatch) enclosingFunction = fnMatch[1] || fnMatch[2] || fnMatch[3];
    }
    if (!enclosingClass) {
      const classMatch = line.match(/(?:class\s+(\w+)|interface\s+(\w+)|type\s+(\w+))/);
      if (classMatch) enclosingClass = classMatch[1] || classMatch[2] || classMatch[3];
    }
    if (enclosingFunction && enclosingClass) break;
  }
  return { enclosingFunction, enclosingClass };
}

function extractImports(content: string): string[] {
  const imports: string[] = [];
  const importRegex = /^import\s+.+\s+from\s+['"]([^'"]+)['"]/gm;
  const requireRegex = /require\s*\(\s*['"]([^'"]+)['"]\s*\)/gm;
  let m;
  while ((m = importRegex.exec(content)) !== null) imports.push(m[1]);
  while ((m = requireRegex.exec(content)) !== null) imports.push(m[1]);
  return imports;
}

export async function smartSearch(
  query: string, org?: string, repo?: string, page = 1, perPage = 10
): Promise<CodeResult[]> {
  const octokit = getClient();
  let q = query;
  if (org) q += " org:" + org;
  if (repo && org) q += " repo:" + org + "/" + repo;
  const result = await octokit.rest.search.code({ q, per_page: perPage, page });
  const enriched: CodeResult[] = [];
  for (const item of result.data.items) {
    let content = '';
    try {
      const fileResult = await octokit.rest.repos.getContent({
        owner: org || item.repository.full_name.split('/')[0],
        repo: repo || item.repository.full_name.split('/')[1],
        path: item.path,
      });
      if (!Array.isArray(fileResult.data) && fileResult.data.encoding === 'base64') {
        content = Buffer.from(fileResult.data.content, 'base64').toString('utf-8');
      } else if (!Array.isArray(fileResult.data)) {
        content = fileResult.data.content || '';
      }
    } catch { content = ''; }
    const lines = content.split('\n');
    const matchLine = lines.findIndex(l => l.toLowerCase().includes(query.toLowerCase()));
    const { enclosingFunction, enclosingClass } = extractEnclosingContext(content, matchLine >= 0 ? matchLine : 0);
    const imports = extractImports(content);
    const relevanceScore = calculateRelevance(query, content, item.path);
    enriched.push({
      name: item.name, path: item.path,
      repository: item.repository.full_name,
      url: item.html_url, sha: item.sha,
      context: { enclosingFunction, enclosingClass, imports, relevanceScore },
    });
  }
  enriched.sort((a, b) => (b.context?.relevanceScore ?? 0) - (a.context?.relevanceScore ?? 0));
  return enriched;
}

export interface QualityIssue {
  line: number;
  type: 'long_function' | 'deep_nesting' | 'magic_number' | 'todo_comment' | 'console_log' | 'unused_import' | 'complex_conditional';
  severity: 'error' | 'warning' | 'info';
  message: string;
}

export interface QualityResult {
  filePath: string;
  score: number;
  totalIssues: number;
  issues: QualityIssue[];
  summary: {
    longFunctions: number;
    deepNesting: number;
    magicNumbers: number;
    todoComments: number;
    consoleLogs: number;
    unusedImports: number;
    complexConditionals: number;
  };
}

function detectNestingLevel(line: string): number {
  let level = 0;
  for (const ch of line) {
    if (ch === '\t') level++;
    else if (ch === ' ') level += (line.length - line.trimStart().length) % 2 === 0 ? 0.5 : 1;
  }
  const leadingSpaces = line.length - line.trimStart().length;
  return Math.floor(leadingSpaces / 2);
}

export function analyzeQuality(content: string, filePath: string): QualityResult {
  const lines = content.split('\n');
  const issues: QualityIssue[] = [];
  const imports = new Set<string>();
  const usedImports = new Set<string>();
  let functionStart = -1;
  let currentFunction = '';
  const summary = { longFunctions: 0, deepNesting: 0, magicNumbers: 0, todoComments: 0, consoleLogs: 0, unusedImports: 0, complexConditionals: 0 };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (/^\s*(import\s|from\s+\S+\s+import)/.test(line)) {
      const importMatch = line.match(/(?:from\s+['"]([^'"]+)['"]|import\s+.*from\s+['"]([^'"]+)['"]|require\s*\(\s*['"]([^'"]+)['"])/);
      if (importMatch) imports.add(importMatch[1] || importMatch[2] || importMatch[3]);
    }

    if (/function\s+\w+|const\s+\w+\s*=\s*(?:async\s*)?\(|(?:async\s+)?\w+\s*\(/.test(trimmed)) {
      if (functionStart >= 0) {
        const funcLength = i - functionStart;
        if (funcLength > 50) {
          issues.push({ line: functionStart + 1, type: 'long_function', severity: 'warning', message: `Function "${currentFunction}" is ${funcLength} lines long (>50)` });
          summary.longFunctions++;
        }
      }
      functionStart = i;
      const fnMatch = trimmed.match(/(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)|(\w+)\s*(?:=\s*(?:async\s*)?\(|:\s*(?:async\s*)?\())/);
      currentFunction = fnMatch?.[1] || fnMatch?.[2] || fnMatch?.[3] || 'anonymous';
    }

    const nesting = detectNestingLevel(line);
    if (nesting > 4) {
      issues.push({ line: i + 1, type: 'deep_nesting', severity: 'warning', message: `Nesting level ${nesting} exceeds 4` });
      summary.deepNesting++;
    }

    if (/\/\/.*\b(TODO|FIXME|HACK)\b|\/\*.*\b(TODO|FIXME|HACK)\b/.test(line)) {
      issues.push({ line: i + 1, type: 'todo_comment', severity: 'info', message: `Unresolved comment: ${trimmed.slice(0, 80)}` });
      summary.todoComments++;
    }

    if (/\bconsole\.(log|warn|error|debug|info)\s*\(/.test(line)) {
      issues.push({ line: i + 1, type: 'console_log', severity: 'warning', message: `Console statement left in code` });
      summary.consoleLogs++;
    }

    if (/=\s*\d{2,}\b/.test(trimmed) && !/const|let|var|import|export/.test(trimmed)) {
      const numMatch = trimmed.match(/(?:=|:\s*)(\d{2,})\b/);
      if (numMatch && parseInt(numMatch[1]) > 10) {
        issues.push({ line: i + 1, type: 'magic_number', severity: 'info', message: `Magic number: ${numMatch[1]}` });
        summary.magicNumbers++;
      }
    }

    if (/\b(if|else if)\s*\(\s*[^)]{60,}\)/.test(line)) {
      issues.push({ line: i + 1, type: 'complex_conditional', severity: 'warning', message: `Complex conditional (>60 chars)` });
      summary.complexConditionals++;
    }
  }

  if (functionStart >= 0) {
    const funcLength = lines.length - functionStart;
    if (funcLength > 50) {
      issues.push({ line: functionStart + 1, type: 'long_function', severity: 'warning', message: `Function "${currentFunction}" is ${funcLength} lines long (>50)` });
      summary.longFunctions++;
    }
  }

  for (const imp of imports) {
    if (!content.replace(/^import.*$/m, '').includes(imp.split('/').pop() || imp)) {
      issues.push({ line: 0, type: 'unused_import', severity: 'warning', message: `Possible unused import: ${imp}` });
      summary.unusedImports++;
    }
  }

  const deduction = issues.reduce((acc, i) => acc + (i.severity === 'error' ? 15 : i.severity === 'warning' ? 8 : 3), 0);
  const score = Math.max(0, 100 - deduction);

  return { filePath, score, totalIssues: issues.length, issues, summary };
}

export interface Vulnerability {
  line: number;
  type: 'sql_injection' | 'xss_injection' | 'hardcoded_secret' | 'insecure_crypto' | 'path_traversal' | 'command_injection' | 'prototype_pollution';
  severity: 'critical' | 'high' | 'medium' | 'low';
  message: string;
  evidence: string;
}

export interface VulnerabilityResult {
  filePath: string;
  totalFound: number;
  criticalCount: number;
  highCount: number;
  vulnerabilities: Vulnerability[];
}

export function detectVulnerabilities(content: string, filePath: string): VulnerabilityResult {
  const lines = content.split('\n');
  const vulns: Vulnerability[] = [];
  const secretPatterns = [
    { re: /(?:api[_-]?key|apikey)\s*[:=]\s*['"][A-Za-z0-9]{16,}['"]/gi, type: 'hardcoded_secret' as const, sev: 'critical' as const },
    { re: /(?:password|passwd|pwd)\s*[:=]\s*['"][^'"]{6,}['"]/gi, type: 'hardcoded_secret' as const, sev: 'critical' as const },
    { re: /(?:token|secret|access_token)\s*[:=]\s*['"][A-Za-z0-9\-_.]{16,}['"]/gi, type: 'hardcoded_secret' as const, sev: 'high' as const },
    { re: /(?:AKIA|ASIA)[A-Z0-9]{16}/g, type: 'hardcoded_secret' as const, sev: 'critical' as const },
  ];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    if (/\.(?:query|execute|raw)\s*\(\s*[`'"].*\$\{/.test(line) || /\.(?:query|execute|raw)\s*\(\s*['"][^'"]*\+\s*\w/.test(line)) {
      vulns.push({ line: i + 1, type: 'sql_injection', severity: 'critical', message: 'Potential SQL injection: string interpolation/concatenation in query', evidence: line.trim().slice(0, 120) });
    }

    if (/innerHTML\s*=|dangerouslySetInnerHTML|v-html|ng-\s*bind-html/.test(line)) {
      vulns.push({ line: i + 1, type: 'xss_injection', severity: 'high', message: 'Potential XSS: direct HTML insertion', evidence: line.trim().slice(0, 120) });
    }

    if (/\beval\s*\(/.test(line) || /new\s+Function\s*\(/.test(line)) {
      const context = lines.slice(Math.max(0, i - 2), i + 3).join('\n');
      if (/\buser\b|\binput\b|\breq\b|\bquery\b|\bparam/.test(context)) {
        vulns.push({ line: i + 1, type: 'command_injection', severity: 'critical', message: 'Potential command injection: eval/Function with user input', evidence: line.trim().slice(0, 120) });
      }
    }

    if (/\bexec\s*\(|\bspawn\s*\(|child_process/.test(line)) {
      const context = lines.slice(Math.max(0, i - 2), i + 3).join('\n');
      if (/\buser\b|\binput\b|\breq\b|\bquery\b|\bparam/.test(context)) {
        vulns.push({ line: i + 1, type: 'command_injection', severity: 'critical', message: 'Potential command injection: child_process with user input', evidence: line.trim().slice(0, 120) });
      }
    }

    if (/\b(MD5|SHA1|createHash\s*\(\s*['"]md5['"]|createHash\s*\(\s*['"]sha1['"])/i.test(line)) {
      vulns.push({ line: i + 1, type: 'insecure_crypto', severity: 'medium', message: 'Insecure cryptographic algorithm', evidence: line.trim().slice(0, 120) });
    }

    if (/\.\.\/|\.\.\\|path\.(?:join|resolve)\s*\(.*\buser\b|\bfs\.(?:readFile|readFileSync|writeFile)\s*\([^)]*\buser\b/i.test(line)) {
      vulns.push({ line: i + 1, type: 'path_traversal', severity: 'high', message: 'Potential path traversal', evidence: line.trim().slice(0, 120) });
    }

    if (/\bObject\.assign\s*\(\s*\w+\s*,\s*(?:req|body|input|query)/.test(line) || /\[.*\]\s*=\s*(?:req|body|input|query)/.test(line)) {
      vulns.push({ line: i + 1, type: 'prototype_pollution', severity: 'high', message: 'Potential prototype pollution', evidence: line.trim().slice(0, 120) });
    }

    for (const sp of secretPatterns) {
      sp.re.lastIndex = 0;
      if (sp.re.test(line)) {
        vulns.push({ line: i + 1, type: sp.type, severity: sp.sev, message: `Hardcoded secret detected`, evidence: line.trim().slice(0, 80) });
        break;
      }
    }
  }

  const criticalCount = vulns.filter(v => v.severity === 'critical').length;
  const highCount = vulns.filter(v => v.severity === 'high').length;
  return { filePath, totalFound: vulns.length, criticalCount, highCount, vulnerabilities: vulns };
}

export interface PatternMatch {
  line: number;
  pattern: string;
  context: string;
}

export interface PatternResult {
  pattern: string;
  totalMatches: number;
  files: { filePath: string; matches: PatternMatch[] }[];
}

export function findPatterns(content: string, filePath: string, pattern: string): PatternResult {
  const lines = content.split('\n');
  const matches: PatternMatch[] = [];
  const regex = new RegExp(pattern, 'gi');
  for (let i = 0; i < lines.length; i++) {
    if (regex.test(lines[i])) {
      const start = Math.max(0, i - 1);
      const end = Math.min(lines.length - 1, i + 1);
      matches.push({ line: i + 1, pattern, context: lines.slice(start, end + 1).join('\n') });
    }
    regex.lastIndex = 0;
  }
  return { pattern, totalMatches: matches.length, files: [{ filePath, matches }] };
}

export function findAntiPatterns(content: string, filePath: string): {
  godClasses: { name: string; line: number; methodCount: number }[];
  shotgunSurgery: { method: string; line: number }[];
  featureEnvy: { line: number; evidence: string }[];
} {
  const lines = content.split('\n');
  const godClasses: { name: string; line: number; methodCount: number }[] = [];
  const shotgunSurgery: { method: string; line: number }[] = [];
  const featureEnvy: { line: number; evidence: string }[] = [];

  let currentClass = '';
  let classStartLine = 0;
  let methodCount = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const classMatch = line.match(/\bclass\s+(\w+)/);
    if (classMatch) {
      if (currentClass && methodCount > 20) {
        godClasses.push({ name: currentClass, line: classStartLine, methodCount });
      }
      currentClass = classMatch[1];
      classStartLine = i + 1;
      methodCount = 0;
    }
    if (/(?:public|private|protected|static)\s+\w+\s+\w+\s*\(/.test(line) || /(?:async\s+)?\w+\s*\([^)]*\)\s*\{/.test(line)) {
      methodCount++;
    }
  }
  if (currentClass && methodCount > 20) {
    godClasses.push({ name: currentClass, line: classStartLine, methodCount });
  }

  for (let i = 0; i < lines.length; i++) {
    if (/\bthis\.\w+\.\w+\.\w+/.test(lines[i])) {
      shotgunSurgery.push({ method: lines[i].trim().slice(0, 60), line: i + 1 });
    }
  }

  for (let i = 0; i < lines.length; i++) {
    const otherObjMatch = lines[i].match(/\b(\w+)\.\w+\(/);
    if (otherObjMatch && !lines[i].includes('this.')) {
      const paramNameMatch = lines[i].match(/\b(\w+)\s*[=:]\s*(?:\w+\.)?\w+\(/);
      if (paramNameMatch && paramNameMatch[1] !== otherObjMatch[1]) {
        featureEnvy.push({ line: i + 1, evidence: lines[i].trim().slice(0, 80) });
      }
    }
  }

  return { godClasses, shotgunSurgery, featureEnvy };
}

export function generateDocs(content: string, filePath: string): {
  functions: { name: string; signature: string; params: string[]; returnType?: string; complexity: string; line: number }[];
  classes: { name: string; line: number; methods: string[] }[];
} {
  const lines = content.split('\n');
  const functions: { name: string; signature: string; params: string[]; returnType?: string; complexity: string; line: number }[] = [];
  const classes: { name: string; line: number; methods: string[] }[] = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fnMatch = line.match(/(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(([^)]*)\)(?:\s*:\s*(\S+))?/);
    if (fnMatch) {
      const params = fnMatch[2].split(',').map(p => p.trim().split(':')[0].trim()).filter(Boolean);
      const bodyLines = lines.slice(i + 1);
      let braceCount = 0;
      let bodyEnd = i;
      for (let j = 0; j < Math.min(bodyLines.length, 200); j++) {
        braceCount += (bodyLines[j].match(/\{/g) || []).length;
        braceCount -= (bodyLines[j].match(/\}/g) || []).length;
        if (braceCount === 0 && j > 0) { bodyEnd = i + j; break; }
      }
      const body = lines.slice(i + 1, bodyEnd).join('\n');
      const complexity = (body.match(/\b(if|else|for|while|switch|case|\?|&&|\|\|)\b/g) || []).length;
      const cplxLabel = complexity < 5 ? 'low' : complexity < 15 ? 'medium' : 'high';
      functions.push({ name: fnMatch[1], signature: line.trim().slice(0, 120), params, returnType: fnMatch[3], complexity: `${cplxLabel} (${complexity} branches)`, line: i + 1 });
    }

    const arrowMatch = line.match(/(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(([^)]*)\)(?:\s*:\s*(\S+))?\s*=>/);
    if (arrowMatch) {
      const params = arrowMatch[2].split(',').map(p => p.trim().split(':')[0].trim()).filter(Boolean);
      functions.push({ name: arrowMatch[1], signature: line.trim().slice(0, 120), params, returnType: arrowMatch[3], complexity: 'low (inline)', line: i + 1 });
    }

    const classMatch = line.match(/\bclass\s+(\w+)/);
    if (classMatch) {
      const methods: string[] = [];
      for (let j = i + 1; j < Math.min(lines.length, i + 100); j++) {
        const methodMatch = lines[j].match(/(?:public|private|protected|static|async)\s+(\w+)\s*\(/);
        if (methodMatch) methods.push(methodMatch[1]);
      }
      classes.push({ name: classMatch[1], line: i + 1, methods });
    }
  }

  return { functions, classes };
}

export interface SearchCodeResult {
  name: string; path: string; repository: string;
  url: string; sha: string;
}

export async function searchCode(
  query: string, org?: string, repo?: string, page = 1, perPage = 10
): Promise<SearchCodeResult[]> {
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