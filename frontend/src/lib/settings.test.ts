import { describe, expect, it } from "vitest";
import { isValidSlug, normalizeSlug, toApiTime, toFormTime } from "./settings";

describe("konversi waktu", () => {
  it("bolak-balik antara format form dan format backend", () => {
    expect(toApiTime("22:00")).toBe("22:00:00");
    expect(toFormTime("07:30:00")).toBe("07:30");
  });
});

describe("slug halaman status", () => {
  it("slug kosong dianggap null", () => {
    expect(normalizeSlug("   ")).toBeNull();
  });

  it("merapikan huruf besar dan spasi", () => {
    expect(normalizeSlug("  My-Status ")).toBe("my-status");
  });

  it.each(["status", "a", "ab-12"])("menerima %j", (slug) => {
    expect(isValidSlug(slug)).toBe(true);
  });

  it.each(["-status", "status-", "Status", "dua kata", "a".repeat(64)])("menolak %j", (slug) => {
    expect(isValidSlug(slug)).toBe(false);
  });
});
