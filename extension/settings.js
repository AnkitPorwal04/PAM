// Shared settings and site rules, used by the background worker and the popup.

export const DEFAULTS = {
  serverUrl: "http://127.0.0.1:8765",
  token: "", // the local API token: run `pam token` and paste it in the popup
  paused: false,
  // Starter allowlist: developer docs and Q&A. Edit it in the popup.
  allowlist: [
    "github.com",
    "stackoverflow.com",
    "developer.mozilla.org",
    "docs.python.org",
    "en.wikipedia.org",
    "news.ycombinator.com",
  ],
};

// Never captured, even if someone adds them to the allowlist: mail, banking,
// payments, health, password managers. Matched against the hostname.
const NEVER = [
  /(^|\.)mail\.google\.com$/, /(^|\.)outlook\.(live|office)\.com$/, /(^|\.)mail\.yahoo\.com$/,
  /(^|\.)proton\.me$/, /(^|\.)icloud\.com$/,
  /bank/, /(^|\.)paypal\.com$/, /(^|\.)venmo\.com$/, /(^|\.)stripe\.com$/, /(^|\.)wise\.com$/,
  /(^|\.)chase\.com$/, /(^|\.)fidelity\.com$/, /(^|\.)schwab\.com$/, /(^|\.)vanguard\.com$/,
  /health/, /(^|\.)mychart\./, /patient/,
  /(^|\.)1password\.com$/, /(^|\.)bitwarden\.com$/, /(^|\.)lastpass\.com$/,
  /^accounts\./, /^login\./, /^auth\./, /^sign-?in\./, /^sso\./,
];

// Pages never captured on any site, even an allowlisted one: signing in, resetting a
// password, and account settings (which can show tokens and keys). Matched against the
// lowercased path. Kept to the start of the path, so an article or a repository that is
// merely called "login" is still captured. The first part allows a language, as in /en-US/login.
const NEVER_PATHS = [
  /^(\/[a-z]{2}([-_][a-z]{2})?)?(\/(users?|accounts?|auth))?\/(log[-_]?in|wp-login|sign[-_]?in|sign[-_]?up|sso|sessions?|(password|forgot|reset)[-_]?(password|reset)?)(\.[a-z]+)?(\/|$)/,
  /^\/oauth2?\/(authorize|token|callback)(\/|$)/,
  /^\/settings(\/|$)/,
];
// GitHub also keeps settings, with secrets and deploy keys, under each repository and organization.
const NEVER_GITHUB_PATHS = [/^\/[^/]+\/[^/]+\/settings(\/|$)/];

function sensitivePath(host, pathname) {
  const path = pathname.toLowerCase().replace(/\/{2,}/g, "/");
  return NEVER_PATHS.some((re) => re.test(path)) || (host === "github.com" && NEVER_GITHUB_PATHS.some((re) => re.test(path)));
}

export async function getSettings() {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULTS));
  return { ...DEFAULTS, ...stored };
}

export async function saveSettings(patch) {
  await chrome.storage.local.set(patch);
}

export function normalizeHost(entry) {
  return entry.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/.*$/, "").replace(/^www\./, "");
}

// "github.com" in the allowlist matches github.com and any subdomain (gist.github.com).
export function siteDecision(url, settings) {
  let u;
  try { u = new URL(url); } catch { return { capture: false, reason: "not a web page" }; }
  if (!["http:", "https:"].includes(u.protocol)) return { capture: false, reason: "not a web page" };
  const host = u.hostname.replace(/^www\./, "");
  if (NEVER.some((re) => re.test(host))) return { capture: false, reason: "sensitive site, never captured", host };
  if (settings.paused) return { capture: false, reason: "paused", host };
  const allowed = settings.allowlist.map(normalizeHost).some((a) => host === a || host.endsWith("." + a));
  if (!allowed) return { capture: false, reason: "not on allowlist", host };
  if (sensitivePath(host, u.pathname)) return { capture: false, reason: "sign-in or settings page, never captured", host };
  return { capture: true, reason: "allowlisted", host };
}

// Drop the #fragment so one page isn't stored once per heading you click.
export function cleanUrl(url) {
  const u = new URL(url);
  u.hash = "";
  return u.toString();
}

// Chrome only lets the extension read the sites you grant it, one at a time.
// These are the match patterns for an allowlist entry: the site and its subdomains.
export function originsFor(host) {
  const h = normalizeHost(host);
  if (!h) return [];
  return [`https://${h}/*`, `https://*.${h}/*`, `http://${h}/*`, `http://*.${h}/*`];
}

// Allowlist entries that Chrome has not granted access to yet.
export async function missingAccess(allowlist) {
  const missing = [];
  for (const host of allowlist.map(normalizeHost).filter(Boolean)) {
    if (!(await chrome.permissions.contains({ origins: originsFor(host) }))) missing.push(host);
  }
  return missing;
}
