import "server-only";
import type { components } from "./schema";

export type HealthResponse = components["schemas"]["Liveness"];

const developmentApiUrl = "http://127.0.0.1:5000";

export async function getHealth(): Promise<HealthResponse> {
  const baseUrl = process.env.API_INTERNAL_URL ?? developmentApiUrl;
  const response = await fetch(new URL("/api/v1/health", baseUrl), {
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) {
    throw new Error(`Health request failed: ${response.status}`);
  }
  return (await response.json()) as HealthResponse;
}
