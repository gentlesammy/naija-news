import { test, expect } from "./fixtures";
test("P7-03 dependency failure is visible and is not a 404", async ({
  page,
}) => {
  const response = await page.goto("/search?q=consortium");
  expect(response?.status()).toBe(200);
  await expect(
    page.getByText(/temporarily unavailable/i).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Page not found" }),
  ).toHaveCount(0);
});
