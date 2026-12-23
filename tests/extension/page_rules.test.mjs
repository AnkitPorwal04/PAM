// Which pages on an allowed site may be captured. Run with: node --test tests/extension/*.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { DEFAULTS, siteDecision } from "../../extension/settings.js";

const settings = { ...DEFAULTS, allowlist: [...DEFAULTS.allowlist, "example.com", "aws.amazon.com"] };
const captured = (url) => siteDecision(url, settings).capture;

for (const url of [
  "https://github.com/login",
  "https://github.com/login?return_to=%2F",
  "https://github.com/LOGIN/",
  "https://github.com//login",
  "https://github.com/login/oauth/authorize?client_id=1",
  "https://github.com/sessions/two-factor/app",
  "https://github.com/password_reset",
  "https://github.com/settings/tokens",
  "https://github.com/settings/tokens/new",
  "https://github.com/someone/repo/settings/secrets/actions",
  "https://github.com/organizations/acme/settings/profile",
  "https://stackoverflow.com/users/login",
  "https://news.ycombinator.com/login?goto=news",
  "https://example.com/en-US/signin",
  "https://example.com/accounts/login/",
  "https://example.com/wp-login.php",
  "https://example.com/forgot-password",
  "https://example.com/reset-password/abc",
  "https://signin.aws.amazon.com/console",
]) test(`never captured: ${url}`, () => assert.equal(captured(url), false));

for (const url of [
  "https://github.com/",
  "https://github.com/someone/login",
  "https://github.com/someone/settings",
  "https://github.com/someone/repo/blob/main/settings/login.py",
  "https://en.wikipedia.org/wiki/Login",
  "https://stackoverflow.com/questions/1/how-to-build-a-login-page",
  "https://docs.python.org/3/library/secrets.html",
  "https://example.com/login-form-tutorial",
  "https://example.com/blog/settings",
  "https://example.com/password-hashing",
]) test(`still captured: ${url}`, () => assert.equal(captured(url), true));

test("the popup can tell a skipped page from a blocked site", () => {
  const d = siteDecision("https://github.com/login", settings);
  assert.equal(d.reason, "sign-in or settings page, never captured");
  assert.equal(d.host, "github.com");
});
