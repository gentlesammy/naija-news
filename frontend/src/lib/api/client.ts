import type { components, paths } from "./schema";
import type { paths as AdminPaths } from "./admin-schema";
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
  admin?: { method: string; csrf?: string; json?: string },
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
      method: admin?.method ?? "GET",
      headers: {
        Accept: "application/json, application/problem+json",
        ...(admin?.csrf
          ? { "X-CSRF-Token": admin.csrf, "Content-Type": "application/json" }
          : {}),
      },
      ...(admin
        ? {
            body: admin.json,
            mode: "same-origin",
            referrer: "",
            // Keep the browser's exact Origin on writes while suppressing Referer.
            referrerPolicy: admin.csrf ? "origin" : "no-referrer",
          }
        : {}),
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
        admin ? undefined : problem,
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

const adminEndpoints = {
  csrf: ["/api/v1/admin/auth/csrf", "get", "AdminCsrf"],
  login: ["/api/v1/admin/auth/login", "post", "AdminChallenge"],
  totp: ["/api/v1/admin/auth/totp", "post", "AdminIdentity"],
  me: ["/api/v1/admin/auth/me", "get", "AdminIdentity"],
  logout: ["/api/v1/admin/auth/logout", "post", "AdminEmpty"],
  stepUp: ["/api/v1/admin/auth/step-up", "post", "AdminStep"],
  start: ["/api/v1/admin/auth/enrolment/start", "post", "AdminChallenge"],
  confirm: ["/api/v1/admin/auth/enrolment/confirm", "post", "AdminCodes"],
  recovery: ["/api/v1/admin/auth/recovery", "post", "AdminChallenge"],
  accept: ["/api/v1/admin/invites/{token}/accept", "post", "AdminChallenge"],
  password: ["/api/v1/admin/auth/password", "post", "AdminEmpty"],
  codes: ["/api/v1/admin/auth/recovery-codes", "post", "AdminCodes"],
  sessions: ["/api/v1/admin/auth/sessions", "get", "AdminSessionList"],
  revokeSession: [
    "/api/v1/admin/auth/sessions/{handle}",
    "delete",
    "AdminEmpty",
  ],
  users: ["/api/v1/admin/users", "get", "AdminUserList"],
  invites: ["/api/v1/admin/users/invites", "get", "AdminInviteList"],
  invite: ["/api/v1/admin/users/invites", "post", "AdminToken"],
  revokeInvite: [
    "/api/v1/admin/users/invites/{invite_id}",
    "delete",
    "AdminEmpty",
  ],
  manage: ["/api/v1/admin/users/{user_id}", "patch", "AdminToken"],
  userSessions: [
    "/api/v1/admin/users/{user_id}/sessions",
    "get",
    "AdminSessionList",
  ],
  revokeUserSession: [
    "/api/v1/admin/users/{user_id}/sessions/{handle}",
    "delete",
    "AdminEmpty",
  ],
} as const satisfies Record<
  string,
  readonly [
    keyof AdminPaths,
    "get" | "post" | "delete" | "patch",
    keyof typeof import("./admin-response-contract.json"),
  ]
>;

export type AdminOperation = keyof typeof adminEndpoints;
type AdminMethods = {
  [K in AdminOperation]: AdminPaths[(typeof adminEndpoints)[K][0]][(typeof adminEndpoints)[K][1]];
};
type AdminParams<K extends AdminOperation> = AdminMethods[K] extends {
  parameters: infer Params;
}
  ? Params
  : never;
type AdminJSON<T> = T extends { content: { "application/json": infer Body } }
  ? Body
  : never;
export type AdminBody<K extends AdminOperation> = AdminMethods[K] extends {
  responses: { 200: infer Response };
}
  ? AdminJSON<Response>
  : never;
export type AdminOptions<K extends AdminOperation> = {
  signal?: AbortSignal;
} & Pick<AdminParams<K>, Extract<keyof AdminParams<K>, "query" | "path">> &
  (AdminMethods[K] extends { requestBody?: infer Body }
    ? AdminJSON<Body> extends never
      ? { body?: never }
      : { body: AdminJSON<Body> }
    : { body?: never });

const proofPattern = /^[A-Za-z0-9_-]{43}$(?![\s\S])/;
const handlePattern = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$(?![\s\S])/i;

function adminUrl(
  pattern: string,
  options: { path?: object; query?: object },
  paged: boolean,
) {
  const keys = [...pattern.matchAll(/\{(\w+)\}/g)].map((match) => match[1]);
  const params = options.path as Record<string, unknown> | undefined;
  if (Object.keys(params ?? {}).some((key) => !keys.includes(key)))
    throw new ApiError("input");
  const endpoint = pattern.replace(/\{(\w+)\}/g, (_segment, key: string) => {
    const value = params?.[key];
    const valid =
      key === "token" || key === "handle"
        ? typeof value === "string" &&
          (key === "token" ? proofPattern : handlePattern).test(value)
        : typeof value === "number" && Number.isSafeInteger(value) && value > 0;
    if (!valid) throw new ApiError("input");
    return encodeURIComponent(String(value));
  });
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (!paged || !["limit", "cursor"].includes(key))
      throw new ApiError("input");
    if (value === undefined) continue;
    if (
      key === "cursor"
        ? typeof value !== "string" || !value.length || value.length > 2048
        : !Number.isInteger(value) || value < 1 || value > 100
    )
      throw new ApiError("input");
    query.set(key, String(value));
  }
  return endpoint + (query.size ? `?${query}` : "");
}

/** Fixed same-origin requests. CSRF belongs only to this client instance and never to storage. */
export function createAdminApiClient(config: { fetch?: typeof fetch } = {}) {
  const transport = config.fetch ?? globalThis.fetch;
  let csrf: string | undefined;
  let epoch = 0;
  function clear() {
    csrf = undefined;
    epoch += 1;
  }
  async function request<K extends AdminOperation>(
    operation: K,
    options: AdminOptions<K>,
  ): Promise<AdminBody<K>> {
    if (!Object.hasOwn(adminEndpoints, operation)) throw new ApiError("input");
    const [pattern, method, schema] = adminEndpoints[operation];
    const url = adminUrl(
      pattern,
      options as { path?: object; query?: object },
      operation === "users" || operation === "invites",
    );
    const token = csrf;
    if (method !== "get" && (!token || !options.body))
      throw new ApiError("input");
    const requestEpoch = epoch;
    const { default: rules } = await import("./admin-response-contract.json");
    const { matchesResponseContract } = await import("./response-validator");
    const result = await jsonRequest(
      url,
      options,
      transport,
      "same-origin",
      schema,
      (name, value) => matchesResponseContract(rules, name, value),
      {
        method: method.toUpperCase(),
        csrf: method === "get" ? undefined : token,
        json: method === "get" ? undefined : JSON.stringify(options.body),
      },
    );
    if (requestEpoch !== epoch || options.signal?.aborted)
      throw new ApiError("aborted");
    const { data } = result.body as { data: { csrf_token?: string } };
    if (data.csrf_token && proofPattern.test(data.csrf_token))
      csrf = data.csrf_token;
    if (["logout", "password", "confirm"].includes(operation)) clear();
    return result.body as AdminBody<K>;
  }
  return {
    request,
    clear,
    csrf: (options: { signal?: AbortSignal } = {}) => request("csrf", options),
  };
}
