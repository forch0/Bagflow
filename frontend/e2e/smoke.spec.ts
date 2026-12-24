import { expect, test } from "@playwright/test";

// Smoke: the login → shell → queue path must never break.
// Requires the backend on :8000 with seeded demo data.

test("landing page is public and links to console", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: /sign in/i }).first()).toBeVisible();
  await expect(page.locator("canvas")).toBeVisible({ timeout: 15_000 });
});

test("unauthenticated visit redirects to login", async ({ page }) => {
  await page.goto("/queue");
  await expect(page).toHaveURL(/\/login/);
});

test("controller can log in and reach the queue", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel(/email/i).fill("controller@bagflow.dev");
  await page.getByLabel(/password/i).fill("bagflow-dev");
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page).toHaveURL(/\/queue/, { timeout: 15_000 });
  await expect(page.locator("tbody tr").first()).toBeVisible({ timeout: 15_000 });
});

test("queue → case workspace navigation", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel(/email/i).fill("controller@bagflow.dev");
  await page.getByLabel(/password/i).fill("bagflow-dev");
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/queue/, { timeout: 15_000 });

  // Cold dev compile can render rows before hydration attaches handlers —
  // retry the click until the router pushes us to the case.
  const row = page.locator("tbody tr").first();
  await expect(async () => {
    await row.click();
    await expect(page).toHaveURL(/\/cases\//, { timeout: 3000 });
  }).toPass({ timeout: 15_000 });
});
