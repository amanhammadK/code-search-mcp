import{Server}from"@modelcontextprotocol/sdk/server/index.js";
import{z}from"zod";
import{searchCode,searchIssues,getRepo,getFile,listFiles}from"./tools/search.js";
const s=new Server({name:"code-search-mcp",version:"1.0.0"},{capabilities:{tools:{}}});
s.setRequestHandler("tools/list",async()=>({tools:[
{name:"search_code",description:"Search code on GitHub",inputSchema:{type:"object",properties:{query:{type:"string"},repo:{type:"string"},limit:{type:"number"}},required:["query"]}},
{name:"search_issues",description:"Search issues/PRs",inputSchema:{type:"object",properties:{query:{type:"string"},repo:{type:"string"},limit:{type:"number"}},required:["query"]}},
{name:"get_repo",description:"Get repository info",inputSchema:{type:"object",properties:{owner:{type:"string"},name:{type:"string"}},required:["owner","name"]}},
{name:"get_file",description:"Get file contents",inputSchema:{type:"object",properties:{owner:{type:"string"},name:{type:"string"},path:{type:"string"}},required:["owner","name","path"]}},
{name:"list_files",description:"List files in a directory",inputSchema:{type:"object",properties:{owner:{type:"string"},name:{type:"string"},path:{type:"string"}},required:["owner","name"]}},
]}));
s.setRequestHandler("tools/call",async(req)=>{const{name:n,arguments:a}=req.params;
switch(n){case"search_code":{const{p}=z.object({query:z.string(),repo:z.string().optional(),limit:z.number().optional()}).parse(a);return{content:[{type:"text",text:JSON.stringify(await searchCode(p.query,p.repo,p.limit))}]}}
case"search_issues":{const{p}=z.object({query:z.string(),repo:z.string().optional(),limit:z.number().optional()}).parse(a);return{content:[{type:"text",text:JSON.stringify(await searchIssues(p.query,p.repo,p.limit))}]}}
case"get_repo":{const{p}=z.object({owner:z.string(),name:z.string()}).parse(a);return{content:[{type:"text",text:JSON.stringify(await getRepo(p.owner,p.name))}]}}
case"get_file":{const{p}=z.object({owner:z.string(),name:z.string(),path:z.string()}).parse(a);return{content:[{type:"text",text:JSON.stringify(await getFile(p.owner,p.name,p.path))}]}}
case"list_files":{const{p}=z.object({owner:z.string(),name:z.string(),path:z.string().optional().default("")}).parse(a);return{content:[{type:"text",text:JSON.stringify(await listFiles(p.owner,p.name,p.path))}]}}
default:throw Error("Unknown tool")}});
export{server};