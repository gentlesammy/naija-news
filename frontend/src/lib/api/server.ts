import "server-only";
import { createApiClient, type HealthResponse } from "./client";

/** Server configuration stays outside the browser-safe transport entry point. */
export function serverApi() {
  return createApiClient({
    baseUrl: process.env.API_INTERNAL_URL ?? "http://127.0.0.1:5000",
  });
}

export async function getHealth(): Promise<HealthResponse> {
  return (await serverApi().request("health", {})).body;
}
