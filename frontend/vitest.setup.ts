import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// Unit route tests have no Next request/cache store. Cache-policy tests replace
// this adapter with an expiring/tag-aware store; production HTTP tests use Next.
vi.mock("next/cache", () => ({
  unstable_cache: (read: () => Promise<unknown>) => read,
  revalidateTag: vi.fn(),
}));

afterEach(cleanup);
