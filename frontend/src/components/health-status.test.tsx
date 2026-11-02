import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HealthStatus } from "./health-status";

describe("HealthStatus", () => {
  it("announces the healthy API state", () => {
    render(<HealthStatus available />);
    expect(screen.getByRole("status")).toHaveTextContent("API status: Healthy");
  });

  it("announces an unavailable API", () => {
    render(<HealthStatus available={false} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "API status: Unavailable",
    );
  });
});
