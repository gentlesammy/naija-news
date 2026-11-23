import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import {
  adminFixture,
  fixturePassword,
  invitationCode,
  member,
  ownerUser,
  recoveryCodes,
  setupCode,
  setupKey,
} from "./admin-fixture";

async function stepUp(page: Page) {
  const code = page.getByRole("textbox", { name: "Authenticator code" });
  await expect(code).toHaveAttribute("autocomplete", "one-time-code");
  await code.fill("654321");
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Identity verified" }),
  ).toBeVisible();
}

async function login(page: Page, email: string) {
  const password = page.getByLabel("Password", { exact: true });
  await expect(password).toHaveAttribute("autocomplete", "current-password");
  await page.getByLabel("Email address").fill(email);
  await password.fill(fixturePassword);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(
    page.getByRole("heading", { name: "Verify your sign-in" }),
  ).toBeFocused();
  const code = page.getByRole("textbox", { name: "Authenticator code" });
  await expect(code).toHaveAttribute("autocomplete", "one-time-code");
  await code.fill("123456");
  await code.press("Enter");
}

async function confirm(page: Page, title: string, detail: string) {
  const dialog = page.getByRole("dialog", { name: title });
  await expect(dialog).toContainText(detail);
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await dialog.getByRole("button", { name: "Confirm" }).click();
}

async function cleanStorage(page: Page) {
  expect(
    await page.evaluate(() => [
      localStorage.length,
      sessionStorage.length,
      document.cookie,
    ]),
  ).toEqual([0, 0, ""]);
}

async function scan(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

test("production documents propagate distinct nonces, apply privacy headers, and keep the public shell separate", async ({
  page,
  request,
}) => {
  const fixture = adminFixture();
  await fixture.attach(page);
  const violations: string[] = [];
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      document.documentElement.setAttribute(
        "data-csp-violation",
        event.violatedDirective,
      );
    });
  });
  page.on("console", (message) => {
    if (/content security policy/i.test(message.text()))
      violations.push(message.text());
  });
  const first = await page.goto("/admin/login");
  await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
  const headers = first!.headers();
  expect(headers["cache-control"]).toContain("no-store");
  expect(headers["x-robots-tag"]).toBe("noindex, nofollow");
  expect(headers["referrer-policy"]).toBe("no-referrer");
  expect(headers["x-frame-options"]).toBe("DENY");
  const policy = headers["content-security-policy"];
  expect(policy).toContain("'strict-dynamic'");
  expect(policy).toContain("frame-ancestors 'none'");
  expect(policy).not.toMatch(/unsafe-inline|unsafe-eval/);
  const nonce = /script-src 'nonce-([^']+)'/.exec(policy)?.[1];
  expect(nonce).toBeTruthy();
  const scripts = [...(await first!.text()).matchAll(/<script\b[^>]*>/g)].map(
    ([tag]) => tag,
  );
  expect(scripts.length).toBeGreaterThan(0);
  expect(scripts.every((tag) => tag.includes(`nonce="${nonce}"`))).toBe(true);
  const unknown = await request.get("/admin/no-such-page");
  expect(unknown.status()).toBe(404);
  expect(unknown.headers()["content-security-policy"]).not.toContain(nonce!);
  expect(unknown.headers()["cache-control"]).toContain("no-store");
  expect(unknown.headers()["x-robots-tag"]).toBe("noindex, nofollow");
  expect(await unknown.text()).toContain("Admin page not found");
  const publicPage = await request.get("/no-such-news-page");
  expect(publicPage.status()).toBe(404);
  expect(publicPage.headers()["content-security-policy"]).toBeUndefined();
  expect(await publicPage.text()).toContain("Skip to news content");
  await expect(page.locator("html")).not.toHaveAttribute("data-csp-violation");
  expect(violations).toEqual([]);
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to admin content" }),
  ).toBeFocused();
  await scan(page);
});

test("password and TOTP sign-in use exact Origin, rotate CSRF, and preserve only safe destinations", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page);
  await page.goto("/admin/sessions");
  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin%2Fsessions$/);
  await login(page, member.email);
  await expect(page).toHaveURL(/\/admin\/sessions$/);
  await expect(page.getByText("Other browser", { exact: true })).toBeVisible();
  const writes = state.requests.filter((item) => item.method === "POST");
  expect(writes.map((item) => item.path)).toEqual([
    "/auth/login",
    "/auth/totp",
  ]);
  expect(
    writes.every(
      (item) => item.origin === new URL(page.url()).origin && !item.referrer,
    ),
  ).toBe(true);
  expect(writes[0].csrf).not.toBe(writes[1].csrf);
  await cleanStorage(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);
  await page.goto("/admin/login?next=//outside.example.test");
  await login(page, member.email);
  await expect(page).toHaveURL(/\/admin\/account$/);
});

test("owner invites, keyboard cancellation, recipient enrolment, and new login", async ({
  page,
  browser,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "owner");
  await page.goto("/admin/invites");
  await expect(
    page.getByRole("heading", { name: "Verify your identity" }),
  ).toBeVisible();
  expect(state.requests.some((item) => item.path === "/users/invites")).toBe(
    false,
  );
  await stepUp(page);
  const email = "invitee@example.test";
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Role", { exact: true }).selectOption("editor");
  const create = page.getByRole("button", { name: "Create invitation" });
  await create.click();
  await expect(page.getByRole("dialog")).toContainText(email);
  await scan(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(create).toBeFocused();
  expect(fixture.database.invites).toHaveLength(0);
  await create.click();
  await confirm(page, "Send invitation", email);
  await expect(page.getByText(invitationCode, { exact: true })).toBeVisible();
  await cleanStorage(page);
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(invitationCode, { exact: true })).toHaveCount(0);
  await expect(page.getByText("Pending", { exact: true })).toBeVisible();

  const recipient = await browser.newPage();
  try {
    await fixture.attach(recipient);
    await recipient.goto(
      new URL(`/admin/invite#token=${invitationCode}`, page.url()).href,
    );
    await expect(recipient).toHaveURL(/\/admin\/invite$/);
    await expect(recipient.getByLabel("Invitation code")).toHaveValue(
      invitationCode,
    );
    await expect(recipient.getByLabel("Choose a password")).toHaveAttribute(
      "autocomplete",
      "new-password",
    );
    await recipient.getByLabel("Choose a password").fill(fixturePassword);
    await recipient.getByRole("button", { name: "Continue" }).click();
    await expect(recipient.getByText(setupKey, { exact: true })).toBeVisible();
    await recipient.getByLabel("Authenticator code").fill("111111");
    await recipient.getByRole("button", { name: "Confirm setup" }).click();
    await expect(
      recipient.getByText(recoveryCodes[0], { exact: true }),
    ).toBeVisible();
    await expect(recipient.getByText(setupKey, { exact: true })).toHaveCount(0);
    await cleanStorage(recipient);
    await recipient.getByRole("button", { name: "Done" }).click();
    await expect(
      recipient.getByText(recoveryCodes[0], { exact: true }),
    ).toHaveCount(0);
    await recipient.getByRole("link", { name: "Go to sign-in" }).click();
    await login(recipient, email);
    await expect(recipient.getByText(email, { exact: true })).toBeVisible();
    await expect(
      recipient.getByRole("link", { name: "Users", exact: true }),
    ).toHaveCount(0);
  } finally {
    await recipient.close();
  }
});

test("owners paginate, revoke sessions, change roles, deactivate, reactivate and reset", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "owner", true);
  await page.goto("/admin/users");
  await expect(page.getByText(ownerUser.email, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByText("Page 2", { exact: true })).toBeVisible();
  await expect(page.getByText(member.email, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "View sessions" }).click();
  await page
    .getByRole("button", { name: "Revoke session for Other browser" })
    .click();
  await confirm(page, "Revoke session", member.email);
  await expect(
    page.getByText("Session revoked.", { exact: true }),
  ).toBeVisible();
  await page.getByLabel(`New role for ${member.email}`).selectOption("editor");
  await page.getByRole("button", { name: "Change role" }).click();
  await confirm(page, "Change role", "will become editor");
  await expect(page.getByText("editor", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Deactivate account" }).click();
  await confirm(page, "Deactivate account", member.email);
  await expect(page.getByText("disabled", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Reactivate account" }).click();
  await confirm(page, "Reactivate account", member.email);
  await expect(page.getByText("active", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Reset authenticator" }).click();
  await confirm(page, "Reset authenticator", member.email);
  await expect(page.getByText(setupCode, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText("pending", { exact: true })).toBeVisible();
  expect(state.requests.filter((item) => item.method === "PATCH")).toHaveLength(
    4,
  );
});

for (const role of ["viewer", "editor"] as const) {
  test(`${role} cannot open owner controls and direct fixture API calls are denied`, async ({
    page,
  }) => {
    const fixture = adminFixture();
    const state = await fixture.attach(page, role, true);
    await page.goto("/admin/users");
    await expect(page.getByRole("main").getByRole("alert")).toContainText(
      "does not have permission",
    );
    await expect(page.getByText(ownerUser.email, { exact: true })).toHaveCount(
      0,
    );
    expect(state.requests.map((item) => item.path)).toEqual(["/auth/me"]);
    const status = await page.evaluate(
      async (token) =>
        (
          await fetch("/api/v1/admin/users/1", {
            method: "PATCH",
            mode: "same-origin",
            referrer: "",
            referrerPolicy: "origin",
            headers: {
              "Content-Type": "application/json",
              "X-CSRF-Token": token,
            },
            body: JSON.stringify({ role: "viewer" }),
          })
        ).status,
      state.csrf,
    );
    expect(status).toBe(403);
    await page.goto("/admin/invites");
    await expect(page.getByRole("main").getByRole("alert")).toContainText(
      "does not have permission",
    );
    await expect(
      page.getByRole("button", { name: "Create invitation" }),
    ).toHaveCount(0);
  });
}

test("a stale selected target and lost owner permissions stop writes", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "owner", true);
  await page.goto("/admin/users");
  await page.getByRole("button", { name: "Next page" }).click();
  await page.getByRole("button", { name: "Deactivate account" }).click();
  fixture.database.users[1].role = "editor";
  await confirm(page, "Deactivate account", member.email);
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Check the current state",
  );
  expect(state.requests.some((item) => item.method === "PATCH")).toBe(false);
  await page.getByRole("button", { name: "Check session" }).click();
  await page.getByRole("button", { name: "Deactivate account" }).click();
  state.actor!.role = "viewer";
  await confirm(page, "Deactivate account", ownerUser.email);
  await expect(
    page.getByRole("button", { name: "Check session" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Check session" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "does not have permission",
  );
  expect(state.requests.some((item) => item.method === "PATCH")).toBe(false);
});

test("network uncertainty clears private state, blocks duplicates, and requires an explicit reread", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "owner", true);
  await page.goto("/admin/users");
  await page.getByRole("button", { name: "Next page" }).click();
  await page.getByRole("button", { name: "Deactivate account" }).click();
  state.fail = { path: "/users/2" };
  await confirm(page, "Deactivate account", member.email);
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "could not be confirmed",
  );
  await expect(page.getByText(member.email, { exact: true })).toHaveCount(0);
  expect(state.requests.filter((item) => item.method === "PATCH")).toHaveLength(
    1,
  );
  await page.getByRole("button", { name: "Check session" }).click();
  await expect(page.getByText(ownerUser.email, { exact: true })).toBeVisible();
  expect(state.requests.filter((item) => item.method === "PATCH")).toHaveLength(
    1,
  );
  await page.getByRole("button", { name: "Deactivate account" }).click();
  await confirm(page, "Deactivate account", ownerUser.email);
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "last active owner",
  );
  await scan(page);
});

test("no protected flash while identity is checked, and revoked current sessions return to sign-in", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "viewer");
  let release!: () => void;
  state.holdIdentity = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.goto("/admin/sessions");
  await expect(page.getByText("Checking your session…")).toBeVisible();
  await expect(page.getByText("This browser", { exact: true })).toHaveCount(0);
  release();
  await page.getByRole("button", { name: "Revoke current session" }).click();
  await confirm(page, "Revoke session", "signs you out of this browser");
  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin%2Fsessions$/);
});

test("step-up expiry, recovery codes, password validation, and responsive layout", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page, "owner", true);
  state.step = new Date(Date.now() + 1200).toISOString();
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto("/admin/account");
  await expect(
    page.getByRole("heading", { name: "Verify your identity" }),
  ).toBeVisible();
  await stepUp(page);
  await page.getByRole("button", { name: "Replace recovery codes" }).click();
  await confirm(
    page,
    "Replace recovery codes",
    "invalidates every unused recovery code",
  );
  await expect(page.getByText(recoveryCodes[0], { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
  await scan(page);
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(recoveryCodes[0], { exact: true })).toHaveCount(
    0,
  );
  await page.getByLabel("Current password").fill(fixturePassword);
  await page
    .getByLabel("New password", { exact: true })
    .fill("new synthetic passphrase");
  await page.getByLabel("Confirm new password").fill("different passphrase");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "must match",
  );
  await expect(page.getByLabel("Current password")).toHaveValue("");
  expect(state.requests.some((item) => item.path === "/auth/password")).toBe(
    false,
  );
  await page.getByLabel("Current password").fill(fixturePassword);
  await page
    .getByLabel("New password", { exact: true })
    .fill("new synthetic passphrase");
  await page
    .getByLabel("Confirm new password")
    .fill("new synthetic passphrase");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);
});

test("expired password challenge, CSRF rejection and Retry-After require explicit action", async ({
  page,
}) => {
  const fixture = adminFixture();
  const state = await fixture.attach(page);
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(member.email);
  await page.getByLabel("Password", { exact: true }).fill(fixturePassword);
  state.fail = { path: "/auth/login", status: 429, retry: "2" };
  const next = page.getByRole("button", { name: "Continue" });
  await next.click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Too many attempts",
  );
  await expect(next).toBeDisabled();
  await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
  await expect(next).toBeEnabled();
  expect(
    state.requests.filter((item) => item.path === "/auth/login"),
  ).toHaveLength(1);
  await page.getByLabel("Password", { exact: true }).fill(fixturePassword);
  await next.click();
  await expect(
    page.getByRole("heading", { name: "Verify your sign-in" }),
  ).toBeFocused();
  state.challenge = "";
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "could not be verified",
  );
  await expect(page.getByLabel("Authenticator code")).toHaveValue("");
  await page.getByRole("button", { name: "Restart", exact: true }).click();
  await expect(page.getByLabel("Email address")).toBeVisible();
  state.csrf = "Z".repeat(43);
  await page.getByLabel("Email address").fill(member.email);
  await page.getByLabel("Password", { exact: true }).fill(fixturePassword);
  await next.click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "setup request could not be verified",
  );
  await expect(page.getByText("private fixture detail")).toHaveCount(0);
});

for (const mode of ["enrolment", "recovery"] as const) {
  test(`${mode} shows a one-time setup key and recovery codes`, async ({
    page,
  }) => {
    const fixture = adminFixture();
    await fixture.attach(page);
    await page.goto(`/admin/${mode}`);
    if (mode === "enrolment")
      await page.getByLabel("Setup code").fill(setupCode);
    else {
      await page.getByLabel("Email address").fill(member.email);
      await page
        .getByLabel("Recovery code", { exact: true })
        .fill(recoveryCodes[1]);
    }
    await page.getByLabel("Password", { exact: true }).fill(fixturePassword);
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText(setupKey, { exact: true })).toBeVisible();
    await page.getByLabel("Authenticator code").fill("111111");
    await page.getByRole("button", { name: "Confirm setup" }).click();
    await expect(
      page.getByText(recoveryCodes[0], { exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Done" }).click();
    await expect(
      page.getByRole("heading", { name: "Authenticator set up" }),
    ).toBeFocused();
    await expect(page.getByText(recoveryCodes[0], { exact: true })).toHaveCount(
      0,
    );
  });
}

for (const width of [640, 1280]) {
  test(`P8A-17 owner keyboard dialog and axe at ${width}px and 200% zoom`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await adminFixture().attach(page, "owner", true);
    await page.goto("/admin/invites");
    await page.getByLabel("Email address").fill("zoom-invitee@example.test");
    const trigger = page.getByRole("button", { name: "Create invitation" });
    await expect(trigger).toBeEnabled();
    const layout = await page.evaluate(() => {
      document.documentElement.style.zoom = "2";
      return {
        zoom: getComputedStyle(document.documentElement).zoom,
        width: document.documentElement.scrollWidth,
        viewport: window.innerWidth,
      };
    });
    expect(layout.zoom).toBe("2");
    expect(layout.width).toBeLessThanOrEqual(layout.viewport + 1);
    await trigger.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Send invitation" });
    const cancel = dialog.getByRole("button", { name: "Cancel" });
    await expect(cancel).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(dialog.getByRole("button", { name: "Confirm" })).toBeFocused();
    await scan(page);
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
  });
}
