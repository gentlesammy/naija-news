import type { components } from "@/lib/api/schema";
import { categoryColor, categoryLetters } from "@/lib/category-icon";

type Props = {
  category?: components["schemas"]["Category"] | null;
  size?: "compact" | "standard";
  decorative?: boolean;
};

/** Server-renderable text icon. Use decorative beside an existing category label. */
export function CategoryIcon({
  category,
  size = "standard",
  decorative = false,
}: Props) {
  const dimension = size === "compact" ? "2rem" : "3rem";
  return (
    <span
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : category?.name || "News"}
      aria-hidden={decorative ? true : undefined}
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        width: dimension,
        height: dimension,
        flexShrink: 0,
        borderRadius: "0.375rem",
        backgroundColor: categoryColor(category?.slug),
        color: "#ffffff",
        fontWeight: 700,
        fontSize: size === "compact" ? "0.75rem" : "1rem",
        lineHeight: 1,
      }}
    >
      {categoryLetters(category?.name)}
    </span>
  );
}
