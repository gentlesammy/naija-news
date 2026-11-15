import "server-only";
import { createHmac, timingSafeEqual } from "node:crypto";

const MAX_BYTES = 32 * 1024;
const WINDOW_SECONDS = 60;
export class RevalidationError extends Error {
  constructor(readonly status: number) {
    super("Refresh request rejected");
  }
}
function reject(status: number): never {
  throw new RevalidationError(status);
}

/** Matches core.revalidate.normalise_tags/core.cache.normalise_scopes, not URL slugs. */
export function allowedTag(value: unknown): value is string {
  if (
    typeof value !== "string" ||
    [...value].length > 200 ||
    [...value].some((character) => character.codePointAt(0)! < 32) ||
    /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(
      value,
    )
  )
    return false;
  if (["articles", "categories", "tags", "publishers"].includes(value))
    return true;
  const separator = value.indexOf(":");
  const kind = value.slice(0, separator);
  const suffix = value.slice(separator + 1);
  if (separator < 0 || !suffix) return false;
  if (["category", "tag", "publisher"].includes(kind)) return true;
  return (
    kind === "story" &&
    /^[0-9]+$(?![\s\S])/.test(suffix) &&
    /[1-9]/.test(suffix)
  );
}

async function boundedBody(request: Request): Promise<Uint8Array> {
  const length = request.headers.get("content-length");
  if (
    length !== null &&
    (!/^[0-9]+$(?![\s\S])/.test(length) || Number(length) > MAX_BYTES)
  )
    reject(413);
  if (!request.body) reject(400);
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    // A slow internal caller must not retain an unbounded request body reader.
    return await Promise.race([
      (async () => {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          bytes += value.byteLength;
          if (bytes > MAX_BYTES) reject(413);
          chunks.push(value);
        }
        if (length !== null && Number(length) !== bytes) reject(400);
        const body = new Uint8Array(bytes);
        let offset = 0;
        for (const chunk of chunks) {
          body.set(chunk, offset);
          offset += chunk.length;
        }
        return body;
      })(),
      new Promise<never>((_, fail) => {
        timer = setTimeout(() => fail(new RevalidationError(408)), 5000);
      }),
    ]);
  } finally {
    clearTimeout(timer);
    // Cancellation also releases a pending read after the deadline/size limit.
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function verifiedTags(
  request: Request,
  secret: string | undefined,
  now = Date.now(),
): Promise<string[]> {
  if (request.method !== "POST") reject(405);
  if (!secret || [...secret].length < 32 || secret.startsWith("change-me"))
    reject(503);
  if (
    !/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(
      request.headers.get("content-type") ?? "",
    ) ||
    request.headers.has("content-encoding")
  )
    reject(415);
  const timestamp = request.headers.get("x-revalidation-timestamp") ?? "";
  const signature = request.headers.get("x-revalidation-signature") ?? "";
  // Fetch combines duplicate headers with commas; these exact formats reject them.
  if (
    !/^[0-9]{1,16}$(?![\s\S])/.test(timestamp) ||
    !Number.isSafeInteger(Number(timestamp)) ||
    Math.abs(Math.floor(now / 1000) - Number(timestamp)) > WINDOW_SECONDS ||
    !/^sha256=[0-9a-f]{64}$(?![\s\S])/.test(signature)
  )
    reject(401);
  const body = await boundedBody(request);
  const expected = createHmac("sha256", secret)
    .update(timestamp, "ascii")
    .update(".", "ascii")
    .update(body)
    .digest();
  if (!timingSafeEqual(expected, Buffer.from(signature.slice(7), "hex")))
    reject(401);
  let value: unknown;
  try {
    value = JSON.parse(
      new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(body),
    );
  } catch {
    return reject(400);
  }
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.keys(value).length !== 1 ||
    !("tags" in value) ||
    !Array.isArray(value.tags) ||
    value.tags.length < 1 ||
    value.tags.length > 100 ||
    !value.tags.every(allowedTag) ||
    new Set(value.tags).size !== value.tags.length
  )
    reject(400);
  return value.tags;
}
