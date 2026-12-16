import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, parseEvents, setSession } from "@/api/client";
import fr from "./i18n/fr.json";
import { direction, list, t } from "./i18n";
import { DAYS, formatTime, overlaps, parseTime } from "./time";

describe("time", () => {
  it("formats and parses the usual spellings", () => {
    expect(formatTime(510)).toBe("08:30");
    for (const text of ["8H", "08:00", "8h00"]) expect(parseTime(text)).toBe(480);
    expect(parseTime("midi")).toBeNull();
    expect(parseTime("25:00")).toBeNull();
  });
  it("compares real intervals, not slot numbers", () => {
    expect(overlaps(480, 585, 510, 615)).toBe(true);
    expect(overlaps(480, 585, 585, 690)).toBe(false);
  });
});

describe("i18n", () => {
  it("has a French label for every day and falls back to the key", () => {
    for (const day of DAYS) expect(t(`days.${day}`)).not.toContain("days.");
    expect(t("nope.missing")).toBe("nope.missing");
    expect(list("help.steps")).toEqual(fr.help.steps);
    expect(direction).toBe("ltr");
  });
});

describe("api client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("splits server-sent events and keeps the unfinished tail", () => {
    const { events, rest } = parseEvents('event: progress\ndata: {"a":1}\n\nevent: done\ndata: {"b"');
    expect(events).toEqual([{ name: "progress", data: { a: 1 } }]);
    expect(rest).toBe('event: done\ndata: {"b"');
  });

  it("sends the token and turns problem details into errors", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Refusé" }), { status: 409 }));
    vi.stubGlobal("fetch", fetch);
    setSession("abc");
    await expect(api.post("/versions", { name: "x" })).rejects.toEqual(new ApiError("Refusé", 409));
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/versions");
    expect(init.headers.get("Authorization")).toBe("Bearer abc");
    expect(init.headers.get("Content-Type")).toBe("application/json");
  });

  it("refreshes an expired session once, then retries", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(new Response("{}", { status: 401 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "new" })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true })));
    vi.stubGlobal("fetch", fetch);
    await expect(api.get("/terms")).resolves.toEqual({ ok: true });
    expect(fetch).toHaveBeenCalledTimes(3);
  });
});
