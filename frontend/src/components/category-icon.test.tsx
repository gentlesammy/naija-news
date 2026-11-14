import { render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  CATEGORY_ICON_COLORS,
  CATEGORY_ICON_NEUTRAL,
} from "@/lib/category-icon";
import { CategoryIcon } from "./category-icon";

describe("CategoryIcon", () => {
  it("exposes the full category label with fixed dimensions and no image asset", () => {
    const { container } = render(
      <CategoryIcon category={{ id: 1, name: "Politics", slug: "politics" }} />,
    );
    expect(screen.getByRole("img", { name: "Politics" })).toHaveTextContent(
      "PO",
    );
    expect(screen.getByRole("img")).toHaveStyle({
      width: "3rem",
      height: "3rem",
    });
    expect(container.querySelector("img,svg,canvas,[src]")).toBeNull();
  });

  it("hides decorative duplicates and provides the neutral fallback", () => {
    const { container } = render(<CategoryIcon decorative size="compact" />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(container.firstChild).toHaveAttribute("aria-hidden", "true");
    expect(container.firstChild).toHaveTextContent("NN");
    expect(container.firstChild).toHaveStyle({ width: "2rem", height: "2rem" });
  });

  it("renders on the server and escapes category labels", () => {
    const html = renderToStaticMarkup(
      <CategoryIcon
        category={{ id: 1, slug: "unknown", name: "<script>alert(1)</script>" }}
      />,
    );
    expect(html).not.toContain("<script>");
    expect(html).not.toMatch(/\bsrc=|<img|<svg/);
    expect(renderToStaticMarkup(<CategoryIcon />)).toContain(
      'aria-label="News"',
    );
  });

  it("keeps white letter contrast above AA on every fixed palette color", () => {
    for (const color of [...CATEGORY_ICON_COLORS, CATEGORY_ICON_NEUTRAL]) {
      const rgb = color
        .match(/[0-9a-f]{2}/g)!
        .map((hex) => parseInt(hex, 16) / 255);
      const linear = rgb.map((v) =>
        v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4,
      );
      const luminance =
        linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
      expect(1.05 / (luminance + 0.05)).toBeGreaterThanOrEqual(4.5);
    }
  });
});
