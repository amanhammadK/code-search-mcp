import { describe, it, expect } from "vitest";
import { searchCode } from "../src/tools/search.js";

describe("searchCode", () => {
  it("should return search results", async () => {
    const results = await searchCode("hello");
    expect(Array.isArray(results)).toBe(true);
    expect(results.length).toBeGreaterThan(0);
    expect(results[0]).toHaveProperty("file");
    expect(results[0]).toHaveProperty("match");
  });

  it("should respect maxResults", async () => {
    const results = await searchCode("test", undefined, 1);
    expect(results.length).toBeLessThanOrEqual(1);
  });
});
