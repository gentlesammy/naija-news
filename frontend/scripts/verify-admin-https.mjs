import { strict as assert } from "node:assert";
import { execFileSync } from "node:child_process";
import { createHmac, randomBytes } from "node:crypto";
import { createInterface } from "node:readline";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "playwright";
import { expect } from "playwright/test";

const control = createInterface({ input: process.stdin });
const messages = control[Symbol.asyncIterator]();
const input = JSON.parse((await messages.next()).value);
const { origin, pin, owner, lockout, compose } = input;
if (
  !/^https:\/\/127\.0\.0\.1:[0-9]+$/.test(origin) ||
  !/^[A-Za-z0-9+/]{43}=$/.test(pin)
) {
  throw new Error("Expected the owned loopback HTTPS fixture");
}
const observations = [];
const api = "/api/v1/admin";
const browser = await chromium.launch({
  // Browser-local exception for the single generated leaf public key.
  args: [`--ignore-certificate-errors-spki-list=${pin}`],
});
const context = await browser.newContext({ baseURL: origin });
const page = await context.newPage();
let currentCase = "initialization";

async function run(name, task) {
  currentCase = name;
  await task();
  observations.push(name);
}

class Factor {
  constructor(key) {
    assert.match(key, /^[A-Z2-7]{32}$/);
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    const bits = Array.from(key, (character) =>
      alphabet.indexOf(character).toString(2).padStart(5, "0"),
    ).join("");
    this.key = key;
    this.secret = Buffer.from(
      bits.match(/.{8}/g).map((part) => parseInt(part, 2)),
    );
    this.last = -1;
  }
  async next() {
    for (let attempt = 0; attempt < 35; attempt++) {
      const now = Date.now();
      const step = Math.floor(now / 30000);
      // Stay away from the end of the verifier's current clock window.
      if (now % 30000 >= 27000) {
        await delay(1000);
        continue;
      }
      const counter = Math.max(
        step - (now % 30000 < 3000 ? 0 : 1),
        this.last + 1,
      );
      if (counter > step + 1) {
        await delay(1000);
        continue;
      }
      this.last = counter;
      const frame = Buffer.alloc(8);
      frame.writeBigUInt64BE(BigInt(counter));
      const digest = createHmac("sha1", this.secret).update(frame).digest();
      const offset = digest.at(-1) & 15;
      return String(
        (digest.readUInt32BE(offset) & 0x7fffffff) % 1000000,
      ).padStart(6, "0");
    }
    throw new Error("No fresh TOTP step");
  }
}

const button = (browserPage, name) =>
  browserPage.getByRole("button", { name, exact: true });
const heading = (browserPage, name) =>
  browserPage.getByRole("heading", { name, exact: true });
const password = (browserPage) =>
  browserPage.getByLabel("Password", { exact: true });
const authenticator = (browserPage) =>
  browserPage.getByRole("textbox", { name: "Authenticator code" });
const savedCodes = (browserPage) =>
  browserPage.locator(".admin-codes code").allTextContents();
const cookie = async (ctx, name) =>
  (await ctx.cookies(origin)).find((item) => item.name === name);

function cookieFlags(entry) {
  assert(
    entry?.secure &&
      entry.httpOnly &&
      entry.sameSite === "Strict" &&
      entry.path === "/",
  );
  assert.equal(entry.domain, "127.0.0.1");
}

async function openPassword(browserPage, email, secret) {
  await browserPage.goto("/admin/login");
  await browserPage.getByLabel("Email address").fill(email);
  await password(browserPage).fill(secret);
  await button(browserPage, "Continue").click();
}

async function login(browserPage, email, secret, factor) {
  await openPassword(browserPage, email, secret);
  await expect(heading(browserPage, "Verify your sign-in")).toBeVisible();
  assert.equal(
    await cookie(browserPage.context(), "__Host-session"),
    undefined,
  );
  cookieFlags(await cookie(browserPage.context(), "__Host-admin-preauth"));
  await authenticator(browserPage).fill(await factor.next());
  await button(browserPage, "Sign in").click();
  await expect(heading(browserPage, "Your account")).toBeVisible();
  await expect(browserPage.getByText(email, { exact: true })).toBeVisible();
  cookieFlags(await cookie(browserPage.context(), "__Host-session"));
  assert.equal(
    await cookie(browserPage.context(), "__Host-admin-preauth"),
    undefined,
  );
}

async function setup(browserPage) {
  await expect(
    heading(browserPage, "Confirm your authenticator"),
  ).toBeVisible();
  const factor = new Factor(
    await browserPage.locator(".admin-once code").textContent(),
  );
  await authenticator(browserPage).fill(await factor.next());
  await button(browserPage, "Confirm setup").click();
  await expect(heading(browserPage, "Recovery codes")).toBeVisible();
  const codes = await savedCodes(browserPage);
  assert.equal(codes.length, 10);
  assert.equal(new Set(codes).size, 10);
  assert.equal(
    await cookie(browserPage.context(), "__Host-session"),
    undefined,
  );
  await button(browserPage, "Done").click();
  await expect(heading(browserPage, "Authenticator set up")).toBeVisible();
  return { factor, codes };
}

async function verify(browserPage) {
  await authenticator(browserPage).fill(await factor.next());
  await button(browserPage, "Verify").click();
  await expect(
    browserPage.getByText("Identity verified.", { exact: true }),
  ).toBeVisible();
}

async function age(deadline) {
  const bearer = (await cookie(context, "__Host-session")).value;
  if (input.control) {
    console.log(JSON.stringify({ deadline, bearer }));
    const reply = JSON.parse((await messages.next()).value);
    if (!reply.aged) {
      const detail = /^[A-Za-z]+Error$/.test(reply.error ?? "")
        ? reply.error
        : "rejected";
      throw new Error(`Deadline fixture ${detail}`);
    }
    return;
  }
  const output = execFileSync(
    "docker",
    [
      ...compose,
      "exec",
      "-T",
      "api-a",
      "python",
      "-m",
      "tests.phase8a_https",
      "age",
    ],
    {
      input: JSON.stringify({ bearer, deadline }),
      stdio: ["pipe", "pipe", "pipe"],
      timeout: 25000,
    },
  );
  assert.equal(JSON.parse(output.toString()).aged, true);
}

let factor;
let codes;
let secret = owner.password;
try {
  await run("trusted-tls-csp-and-frame-denial", async () => {
    await page.addInitScript(() => {
      document.addEventListener("securitypolicyviolation", () => {
        document.documentElement.setAttribute("data-csp-violation", "true");
      });
    });
    const response = await page.goto("/admin/login");
    assert.equal(response.status(), 200);
    assert.match(
      response.securityDetails
        ? (await response.securityDetails()).protocol
        : "",
      /^TLS/,
    );
    await expect(password(page)).toBeVisible();
    const headers = response.headers();
    const csp = headers["content-security-policy"];
    assert.match(csp, /frame-ancestors 'none'/);
    assert.doesNotMatch(csp, /unsafe-inline|unsafe-eval/);
    const nonce = /script-src 'nonce-([^']+)' 'strict-dynamic'/.exec(csp)?.[1];
    assert(nonce);
    const scripts = [...(await response.text()).matchAll(/<script\b[^>]*>/g)];
    assert(
      scripts.length > 0 &&
        scripts.every(([tag]) => tag.includes(`nonce="${nonce}"`)),
    );
    assert.equal(headers["x-frame-options"], "DENY");
    assert.match(headers["cache-control"], /no-store/);
    assert.equal(headers["referrer-policy"], "no-referrer");
    await expect(page.locator("html")).not.toHaveAttribute(
      "data-csp-violation",
      "true",
    );
    const framePage = await browser.newPage();
    try {
      const denial = framePage.waitForEvent("console", {
        predicate: (message) =>
          /frame-ancestors|X-Frame-Options/i.test(message.text()),
        timeout: 10000,
      });
      await framePage.setContent(
        `<iframe src="${origin}/admin/login"></iframe>`,
      );
      await denial;
    } finally {
      await framePage.close();
    }
  });

  await run("owner-enrolment-and-first-party-cookies", async () => {
    await page.goto("/admin/enrolment");
    await page.getByLabel("Setup code").fill(owner.setup);
    await password(page).fill(secret);
    await button(page, "Continue").click();
    ({ factor, codes } = await setup(page));
    await login(page, owner.email, secret, factor);
    assert.deepEqual(
      await page.evaluate(() => [localStorage.length, sessionStorage.length]),
      [0, 0],
    );
  });

  await run("owner-invitation-enrolment-and-sign-in", async () => {
    await page.goto("/admin/invites");
    await verify(page);
    const email = "browser-invitee@example.test";
    await page.getByLabel("Email address").fill(email);
    await button(page, "Create invitation").click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Confirm" })
      .click();
    await expect(heading(page, "Invitation code")).toBeVisible();
    const token = await page.locator(".admin-once code").textContent();
    await button(page, "Done").click();
    const recipientContext = await browser.newContext({ baseURL: origin });
    try {
      const recipient = await recipientContext.newPage();
      await recipient.goto(`/admin/invite#token=${token}`);
      await expect(recipient).toHaveURL(`${origin}/admin/invite`);
      await recipient.getByLabel("Choose a password").fill(secret);
      await button(recipient, "Continue").click();
      const enrolled = await setup(recipient);
      await login(recipient, email, secret, enrolled.factor);
      await recipient.goto("/admin/users");
      await expect(
        recipient.getByRole("main").getByRole("alert"),
      ).toContainText("does not have permission");
    } finally {
      await recipientContext.close();
    }
  });

  await run("step-up-expiry-password-change-and-logout", async () => {
    await age("step-up");
    await page.goto("/admin/users");
    await expect(heading(page, "Verify your identity")).toBeVisible();
    await expect(page.getByText(owner.email, { exact: true })).toHaveCount(0);
    await page.goto("/admin/account");
    await verify(page);
    const replacement = randomBytes(32).toString("hex");
    await page.getByLabel("Current password", { exact: true }).fill(secret);
    await page.getByLabel("New password", { exact: true }).fill(replacement);
    await page
      .getByLabel("Confirm new password", { exact: true })
      .fill(replacement);
    await button(page, "Change password").click();
    await expect(page).toHaveURL(`${origin}/admin/login`);
    assert.equal(await cookie(context, "__Host-session"), undefined);
    secret = replacement;
    await login(page, owner.email, secret, factor);
    await button(page, "Sign out").click();
    await expect(page).toHaveURL(`${origin}/admin/login`);
    assert.equal(await cookie(context, "__Host-session"), undefined);
  });

  await run("recovery-and-idle-session-expiry", async () => {
    await page.goto("/admin/recovery");
    await page.getByLabel("Email address").fill(owner.email);
    await password(page).fill(secret);
    await page.getByLabel("Recovery code", { exact: true }).fill(codes[0]);
    await button(page, "Continue").click();
    ({ factor, codes } = await setup(page));
    await login(page, owner.email, secret, factor);
    await age("idle");
    const denied = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === `${api}/auth/me` &&
        response.status() === 401,
    );
    await page.goto("/admin/sessions");
    await expect(heading(page, "Admin sign-in")).toBeVisible();
    await expect(page).toHaveURL(/[?]next=%2Fadmin%2Fsessions$/);
    await denied;
  });

  await run("login-lockout-at-real-threshold", async () => {
    const lockContext = await browser.newContext({ baseURL: origin });
    try {
      const locked = await lockContext.newPage();
      for (let attempt = 0; attempt < 5; attempt++) {
        await openPassword(locked, lockout.email, lockout.password + "x");
        await expect(locked.getByRole("main").getByRole("alert")).toContainText(
          "could not be verified",
        );
      }
      await openPassword(locked, lockout.email, lockout.password);
      await expect(locked.getByRole("main").getByRole("alert")).toContainText(
        "Too many attempts",
      );
      assert.equal(await cookie(lockContext, "__Host-session"), undefined);
    } finally {
      await lockContext.close();
    }
  });
  // The parent consumes this private channel. Its evidence keeps only case names.
  console.log(
    JSON.stringify({
      observations,
      primary: {
        email: owner.email,
        password: secret,
        key: factor.key,
        last: factor.last,
      },
    }),
  );
} catch (error) {
  console.log(
    JSON.stringify({
      observations,
      failure: currentCase,
      error: error.name,
      line: /verify-admin-https\.mjs:(\d+):\d+/.exec(error.stack ?? "")?.[1],
      fixture: /^Deadline fixture [A-Za-z]+$/.test(error.message)
        ? error.message
        : undefined,
    }),
  );
  process.exitCode = 1;
} finally {
  control.close();
  await browser.close();
}
