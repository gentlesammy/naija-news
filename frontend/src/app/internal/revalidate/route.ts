import { revalidateTag } from "next/cache";
import { RevalidationError, verifiedTags } from "@/lib/revalidation";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function methodNotAllowed() {
  return new Response(null, {
    status: 405,
    headers: { Allow: "POST", "Cache-Control": "no-store" },
  });
}
export const GET = methodNotAllowed;
export const HEAD = methodNotAllowed;
export const OPTIONS = methodNotAllowed;
export const PUT = methodNotAllowed;
export const PATCH = methodNotAllowed;
export const DELETE = methodNotAllowed;

export async function POST(request: Request) {
  const headers = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex" };
  try {
    const tags = await verifiedTags(request, process.env.REVALIDATION_SECRET);
    // Validate the entire batch before the first effect. Retries may safely repeat it.
    for (const tag of tags) revalidateTag(tag, { expire: 0 });
    return new Response(null, { status: 204, headers });
  } catch (error) {
    const status = error instanceof RevalidationError ? error.status : 503;
    // Never echo or log packet bytes, headers, signatures or configuration.
    return new Response(null, {
      status,
      headers: {
        ...headers,
        ...(status === 503 ? { "Retry-After": "5" } : {}),
      },
    });
  }
}
