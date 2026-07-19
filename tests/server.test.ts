import { describe, it, expect } from "vitest";
import { searchCode, getRepo, listFiles, getFile } from "../src/tools/search.js";

describe("code search tools", () => {
  it("searchCode throws without GITHUB_TOKEN", async () => {
    const tok = process.env.GITHUB_TOKEN;
    delete process.env.GITHUB_TOKEN;
    await expect(searchCode("foo")).rejects.toThrow(/GITHUB_TOKEN/);
    if (tok) process.env.GITHUB_TOKEN = tok;
  });

  it("getRepo returns null on missing repo", async () => {
    expect(await getRepo("this-org-does-not-exist-xyz", "no-repo")).toBeNull();
  });

  it("listFiles returns empty on missing repo", async () => {
    expect(await listFiles("this-org-does-not-exist-xyz", "no-repo")).toEqual([]);
  });

  it("getFile returns null on missing repo", async () => {
    expect(await getFile("this-org-does-not-exist-xyz", "no-repo", "x.ts")).toBeNull();
  });
});
