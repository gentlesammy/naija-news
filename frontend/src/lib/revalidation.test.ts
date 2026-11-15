// @vitest-environment node
import { createHmac } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { revalidateTag } from "next/cache";
import { POST } from "@/app/internal/revalidate/route";
import { allowedTag, verifiedTags } from "./revalidation";
import fixtures from "./fixtures/revalidation-python.json";

const now = 1700000000000;
const secret = fixtures.secret;
function request(
  body = '{"tags":["articles"]}',
  overrides: Record<string, string> = {},
) {
  const timestamp = overrides["x-revalidation-timestamp"] ?? String(now / 1000);
  const signature =
    "sha256=" +
    createHmac("sha256", secret)
      .update(timestamp + ".")
      .update(body)
      .digest("hex");
  return new Request("http://internal.fixture/internal/revalidate", {
    method: "POST",
    body,
    headers: {
      "content-type": "application/json",
      "x-revalidation-timestamp": timestamp,
      "x-revalidation-signature": signature,
      ...overrides,
    },
  });
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(now);
  vi.stubEnv("REVALIDATION_SECRET", secret);
  vi.mocked(revalidateTag).mockClear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

describe("signed internal refresh receiver", () => {
  it.each(fixtures.cases)(
    "accepts Python exact-byte $name packets and duplicate deliveries",
    async (packet) => {
      const packetRequest = () =>
        new Request("http://internal.fixture/internal/revalidate", {
          method: "POST",
          body: Buffer.from(packet.body_base64, "base64"),
          headers: {
            "content-type": "application/json",
            "x-revalidation-timestamp": packet.timestamp,
            "x-revalidation-signature": packet.signature,
          },
        });
      for (let repeat = 0; repeat < 2; repeat++) {
        const response = await POST(packetRequest());
        expect(response.status).toBe(204);
        expect(await response.text()).toBe("");
        expect(response.headers.get("cache-control")).toBe("no-store");
      }
      expect(vi.mocked(revalidateTag).mock.calls).toEqual(
        [...packet.tags, ...packet.tags].map((tag) => [tag, { expire: 0 }]),
      );
    },
  );
  it.each([-60, 60])(
    "accepts the inclusive %i second timestamp boundary",
    async (offset) => {
      expect(
        (
          await POST(
            request(undefined, {
              "x-revalidation-timestamp": String(now / 1000 + offset),
            }),
          )
        ).status,
      ).toBe(204);
    },
  );
  it.each<Record<string, string>>([
    { "x-revalidation-timestamp": "" },
    { "x-revalidation-timestamp": "1700000000, 1700000000" },
    { "x-revalidation-timestamp": "1700000061" },
    { "x-revalidation-timestamp": "1699999939" },
    { "x-revalidation-timestamp": "1e9" },
    { "x-revalidation-signature": "" },
    { "x-revalidation-signature": "sha256=" + "0".repeat(64) },
    { "x-revalidation-signature": "sha256=" + "f".repeat(63) },
    { "x-revalidation-signature": "sha256=" + "F".repeat(64) },
    {
      "x-revalidation-signature":
        fixtures.cases[0].signature + ", " + fixtures.cases[0].signature,
    },
  ])(
    "rejects invalid/duplicate authentication headers %j without effects",
    async (headers) => {
      expect((await POST(request(undefined, headers))).status).toBe(401);
      expect(revalidateTag).not.toHaveBeenCalled();
    },
  );
  it("authenticates raw bytes before parsing, including insignificant JSON whitespace", async () => {
    const original = request();
    const tampered = new Request(original.url, {
      method: "POST",
      headers: original.headers,
      body: '{ "tags":["articles"]}',
    });
    expect((await POST(tampered)).status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it.each([
    "not json",
    "null",
    "[]",
    "{}",
    '{"tags":"articles"}',
    '{"tags":[]}',
    '{"tags":["articles","articles"]}',
    '{"tags":["articles","global"]}',
    '{"tags":["tag_dictionary"]}',
    '{"tags":["unknown:x"]}',
    '{"tags":["story:0"]}',
    '{"tags":["story:-1"]}',
    '{"tags":["story:١"]}',
    '{"tags":["category:"]}',
    '{"tags":["tag:x\\n"]}',
    '{"tags":[false]}',
    '{"tags":["tag:\\ud800"]}',
    JSON.stringify({ tags: ["tag:" + "a".repeat(197)] }),
    JSON.stringify({
      tags: Array.from({ length: 101 }, (_, i) => "story:" + (i + 1)),
    }),
    '{"tags":["articles"],"other":true}',
    "\ufeff" + '{"tags":["articles"]}',
  ])("rejects the entire malformed/unauthorized batch %s", async (body) => {
    expect((await POST(request(body))).status).toBe(400);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it("enforces the streamed byte limit without relying on Content-Length", async () => {
    expect((await POST(request("x".repeat(32769)))).status).toBe(413);
    expect(
      (await POST(request(undefined, { "content-length": "32769" }))).status,
    ).toBe(413);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it("rejects signed invalid UTF-8", async () => {
    const body = Buffer.from([0xc3, 0x28]);
    const stamp = String(now / 1000);
    const packet = new Request("http://internal.fixture/internal/revalidate", {
      method: "POST",
      body,
      headers: {
        "content-type": "application/json",
        "x-revalidation-timestamp": stamp,
        "x-revalidation-signature":
          "sha256=" +
          createHmac("sha256", secret)
            .update(stamp + ".")
            .update(body)
            .digest("hex"),
      },
    });
    expect((await POST(packet)).status).toBe(400);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it.each([
    "text/plain",
    "application/json; charset=latin1",
    "application/json, application/json",
  ])("rejects %s content types", async (type) => {
    expect(
      (await POST(request(undefined, { "content-type": type }))).status,
    ).toBe(415);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it("rejects encoded input and a body/length mismatch", async () => {
    expect(
      (await POST(request(undefined, { "content-encoding": "gzip" }))).status,
    ).toBe(415);
    expect(
      (await POST(request(undefined, { "content-length": "1" }))).status,
    ).toBe(400);
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it.each(["", "short", "change-me-with-at-least-32-random-characters"])(
    "fails closed for unconfigured secrets",
    async (value) => {
      vi.stubEnv("REVALIDATION_SECRET", value);
      const response = await POST(request());
      expect(response.status).toBe(503);
      expect(response.headers.get("retry-after")).toBe("5");
      expect(revalidateTag).not.toHaveBeenCalled();
    },
  );
  it("rejects methods before invalidation", async () => {
    await expect(
      verifiedTags(new Request("http://internal.fixture/"), secret),
    ).rejects.toMatchObject({ status: 405 });
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it("bounds slow streams and cancels their reader", async () => {
    const cancel = vi.fn();
    const stream = new ReadableStream({ cancel });
    const req = new Request("http://internal.fixture/", {
      method: "POST",
      body: stream,
      // Node streaming Request requires duplex; web RequestInit omits this extension.
      ...({ duplex: "half" } as object),
      headers: request().headers,
    });
    const pending = POST(req);
    await vi.advanceTimersByTimeAsync(5000);
    expect((await pending).status).toBe(408);
    expect(cancel).toHaveBeenCalledOnce();
    expect(revalidateTag).not.toHaveBeenCalled();
  });
  it("matches code-point length and positive ASCII story IDs without numeric rounding", () => {
    expect(allowedTag("tag:" + "😀".repeat(196))).toBe(true);
    expect(allowedTag("story:" + "9".repeat(194))).toBe(true);
    expect(allowedTag("story:00001")).toBe(true);
    expect(allowedTag("tag:x\u007f")).toBe(true); // Python rejects <32, not DEL.
  });
});
