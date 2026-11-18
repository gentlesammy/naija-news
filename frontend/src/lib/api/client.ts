import type { components, paths } from "./schema";
import { matchesContract } from "./contract";
import { responseFreshness, type Freshness } from "./freshness";

type ApiPath = keyof paths;
const endpoints = {
  health: "/api/v1/health",
  readiness: "/api/v1/health/ready",
  articles: "/api/v1/articles",
  article: "/api/v1/articles/{id}",
  categories: "/api/v1/categories",
  tags: "/api/v1/tags",
  tag: "/api/v1/tags/{slug}",
  publishers: "/api/v1/publishers",
  publisher: "/api/v1/publishers/{slug}",
  stories: "/api/v1/stories",
  story: "/api/v1/stories/{id}",
  search: "/api/v1/search",
  updates: "/api/v1/updates",
} as const satisfies Record<string, ApiPath>;
export type Operation = keyof typeof endpoints;
type Method<K extends Operation> = paths[(typeof endpoints)[K]]["get"];
type Parameters<K extends Operation> = Method<K>["parameters"];
export type RequestOptions<K extends Operation> = Pick<
  Parameters<K>,
  Extract<keyof Parameters<K>, "query" | "path">
> & { signal?: AbortSignal };
export type ApiBody<K extends Operation> =
  Method<K>["responses"][200]["content"]["application/json"];
export type HealthResponse = components["schemas"]["Liveness"];
export type ApiResult<K extends Operation> = {
  body: ApiBody<K>;
  freshness: Freshness;
};
const responseSchemas = {
  health: "Liveness",
  readiness: "Readiness",
  articles: "ArticleList",
  article: "ArticleDetail",
  categories: "CategoryList",
  tags: "TagList",
  tag: "TagDetail",
  publishers: "PublisherList",
  publisher: "PublisherDetail",
  stories: "StoryList",
  story: "StoryDetail",
  search: "SearchList",
  updates: "Updates",
} as const;
const queryKeys: Record<Operation, readonly string[]> = {
  health: [],
  readiness: [],
  articles: ["limit", "cursor", "category", "tag", "publisher", "since"],
  article: [],
  categories: ["limit", "cursor"],
  tags: ["limit", "cursor", "kind", "q"],
  tag: [],
  publishers: ["limit", "cursor", "q"],
  publisher: [],
  stories: ["limit", "cursor", "category", "tag"],
  story: ["limit", "cursor"],
  search: ["limit", "cursor", "q", "category", "publisher"],
  updates: ["since"],
};
export type ApiFailure =
  | "problem"
  | "http"
  | "contract"
  | "network"
  | "timeout"
  | "aborted"
  | "input";
export class ApiError extends Error {
  constructor(
    public readonly kind: ApiFailure,
    public readonly status?: number,
    public readonly problem?: components["schemas"]["Problem"],
    public readonly retryAfterSeconds?: number,
  ) {
    super(`News API ${kind}${status ? ` (${status})` : ""}`);
    this.name = "ApiError";
  }
}

export function retryAfterSeconds(
  value: string | null,
  now = Date.now(),
): number | undefined {
  if (!value) return undefined;
  if (/^\d+$/.test(value)) {
    const seconds = Number(value);
    return Number.isSafeInteger(seconds) ? seconds : undefined;
  }
  // Only HTTP dates, not strings that Date.parse interprets as a year or month.
  if (
    !/^[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT$/.test(value)
  )
    return undefined;
  const date = Date.parse(value);
  return Number.isFinite(date)
    ? Math.max(0, Math.ceil((date - now) / 1000))
    : undefined;
}

function checkedBase(base: string): string {
  if (!base) return "";
  try {
    const url = new URL(base);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.pathname !== "/" ||
      url.search ||
      url.hash
    )
      throw new Error();
    return url.origin;
  } catch {
    throw new ApiError("input");
  }
}

function operationUrl<K extends Operation>(
  operation: K,
  options: RequestOptions<K>,
  base: string,
): string {
  if (!Object.hasOwn(endpoints, operation)) throw new ApiError("input");
  let path: string = endpoints[operation];
  const expectedPath = [...path.matchAll(/\{(\w+)\}/g)].map(
    (match) => match[1],
  );
  const suppliedPath = options.path as Record<string, unknown> | undefined;
  if (
    Object.keys(suppliedPath ?? {}).some((key) => !expectedPath.includes(key))
  )
    throw new ApiError("input");
  for (const key of expectedPath) {
    const value = suppliedPath?.[key];
    if (
      key === "id"
        ? typeof value !== "number" || !Number.isSafeInteger(value) || value < 1
        : typeof value !== "string" ||
          value.length > 100 ||
          !/^[a-z0-9]+(?:-[a-z0-9]+)*$(?![\s\S])/.test(value)
    )
      throw new ApiError("input");
    path = path.replace(`{${key}}`, encodeURIComponent(String(value)));
  }
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (
      !queryKeys[operation].includes(key) ||
      (value !== undefined &&
        typeof value !== "string" &&
        typeof value !== "number")
    )
      throw new ApiError("input");
    if (value !== undefined) query.set(key, String(value));
  }
  query.sort();
  return `${base}${path}${query.size ? `?${query}` : ""}`;
}

/** Only fixed public operations are exposed. No cookies, secrets or caller headers. */
export function createApiClient(
  config: { baseUrl?: string; fetch?: typeof fetch } = {},
) {
  const base = checkedBase(
    config.baseUrl ?? process.env.NEXT_PUBLIC_API_URL ?? "",
  );
  const transport = config.fetch ?? globalThis.fetch;
  return {
    async request<K extends Operation>(
      operation: K,
      options: RequestOptions<K>,
    ): Promise<ApiResult<K>> {
      const url = operationUrl(operation, options, base);
      const result = await jsonRequest(
        url,
        options,
        transport,
        "omit",
        responseSchemas[operation],
        (name, value) =>
          matchesContract(
            name as keyof typeof import("./response-contract.json"),
            value,
          ),
      );
      return {
        body: result.body as ApiBody<K>,
        freshness: ["health", "readiness", "updates"].includes(operation)
          ? { receivedAt: result.receivedAt, expiresAt: null }
          : responseFreshness(
              result.headers,
              result.startedAt,
              result.receivedAt,
              ["story", "stories", "search"].includes(operation) ? 5 : 60,
            ),
      };
    },
  };
}

async function jsonRequest(
  url: string,
  options: { signal?: AbortSignal },
  transport: typeof fetch,
  credentials: RequestCredentials,
  schemaName: string,
  validate: (name: string, value: unknown) => boolean,
) {
  const controller = new AbortController();
  let timedOut = false;
  const abort = () => controller.abort();
  if (options.signal?.aborted) throw new ApiError("aborted");
  options.signal?.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 5000);
  const startedAt = Date.now();
  try {
    const response = await transport(url, {
      method: "GET",
      headers: { Accept: "application/json, application/problem+json" },
      credentials: credentials,
      cache: "no-store",
      redirect: "error",
      signal: controller.signal,
    });
    if (response.status === 304) throw new ApiError("contract", 304);
    const contentType = response.headers
      .get("content-type")
      ?.split(";")[0]
      .trim()
      .toLowerCase();
    const retry = retryAfterSeconds(response.headers.get("retry-after"));
    if (!response.ok) {
      let problem: components["schemas"]["Problem"] | undefined;
      if (contentType === "application/problem+json") {
        const value: unknown = await response.json().catch(() => null);
        if (validate("Problem", value)) {
          const candidate = value as components["schemas"]["Problem"];
          if (
            candidate.status === response.status &&
            typeof candidate.code === "string"
          )
            problem = candidate;
        }
      }
      throw new ApiError(
        problem ? "problem" : "http",
        response.status,
        problem,
        retry,
      );
    }
    if (response.status !== 200 || contentType !== "application/json")
      throw new ApiError("contract", response.status);
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      throw new ApiError("contract", response.status);
    }
    if (!validate(schemaName, body))
      throw new ApiError("contract", response.status);
    return {
      body,
      headers: response.headers,
      startedAt,
      receivedAt: Date.now(),
    };
  } catch (error) {
    if (options.signal?.aborted) throw new ApiError("aborted");
    if (timedOut) throw new ApiError("timeout");
    if (error instanceof ApiError) throw error;
    throw new ApiError("network");
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener("abort", abort);
  }
}

/** Fixed same-origin admin operations; never uses public/private origin adapters. */
export function createAdminApiClient(config: { fetch?: typeof fetch } = {}) {
  const transport = config.fetch ?? globalThis.fetch;
  return {
    async csrf(options: { signal?: AbortSignal } = {}) {
      const { default: rules } = await import("./admin-response-contract.json");
      const { matchesResponseContract } = await import("./response-validator");
      const result = await jsonRequest(
        "/api/v1/admin/auth/csrf",
        options,
        transport,
        "same-origin",
        "AdminCsrf",
        (name, value) => matchesResponseContract(rules, name, value),
      );
      return result.body as import("./admin-schema").paths["/api/v1/admin/auth/csrf"]["get"]["responses"][200]["content"]["application/json"];
    },
  };
}
