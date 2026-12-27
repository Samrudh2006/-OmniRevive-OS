#!/usr/bin/env node
/**
 * Build a GitHub Pages mirror of the OmniRevive-OS frontend.
 *
 * The live site is one Render service: the static frontend and the FastAPI
 * backend are the same origin. GitHub Pages serves this repo from
 * /-OmniRevive-OS/, and it has no backend at all, so two things have to change
 * for the mirror to be a real fallback rather than a page of broken links:
 *
 *   1. Every root-absolute path (/static/styles/main.css, /assets/x.webp,
 *      /architecture) has to carry the mirror's base path, or it resolves
 *      against samrudh2006.github.io and 404s.
 *   2. Every API call (/api/..., /aws/...) has to name the Render origin
 *      explicitly, because there is no same-origin server to proxy to.
 *
 * The route mapping is read from vercel.json rather than hardcoded, so a new
 * page added to the live rewrites shows up here too.
 *
 * One thing the mirror cannot have: GET /api/v1/session/demo answers 403
 * BROWSER_SESSION_ONLY here, because the backend issues a demo-session cookie
 * only to a browser it served itself (Sec-Fetch-Site none or same-origin) and
 * a mirror fetch is cross-site. That refusal is deliberate and is not worth
 * weakening: the endpoint is additive, nothing depends on the cookie yet, and
 * js/demo-session.js treats the refusal as "no session" rather than an error,
 * so a visitor sees nothing broken.
 */
import { existsSync, readFileSync, writeFileSync, mkdirSync, readdirSync, statSync, copyFileSync, rmSync } from "node:fs";
import { join, dirname, relative, extname } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = dirname(dirname(fileURLToPath(import.meta.url)));
const srcDir = join(repoRoot, "frontend");
const outDir = join(repoRoot, "dist-mirror");
const BASE = "/-OmniRevive-OS";
const API_ORIGIN = "https://razorrevive-os.onrender.com";

// --- route map from vercel.json -------------------------------------------
const vercel = JSON.parse(readFileSync(join(repoRoot, "vercel.json"), "utf8"));
const routeMap = new Map(); // "/architecture" -> "pages/architecture.html"
const prefixRules = []; // [regex, replacementTemplate]
for (const r of vercel.rewrites || []) {
  const src = r.source;
  const dest = r.destination;
  if (dest.startsWith("http")) continue; // proxied to Render: handled as API origin
  if (src.includes("(.*)")) {
    // e.g. "/static/(.*)" -> "/$1": escape the literal parts, keep the capture
    const esc = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const [pre, post] = src.split("(.*)");
    const re = new RegExp("^" + esc(pre) + "(.*)" + esc(post) + "$");
    prefixRules.push([re, dest]);
  } else {
    routeMap.set(src, dest.replace(/^\//, ""));
  }
}

const isRoute = (p) => routeMap.has(p);
const stripQuery = (p) => {
  const i = p.indexOf("?");
  return i === -1 ? p : p.slice(0, i);
};
const queryOf = (p) => {
  const i = p.indexOf("?");
  return i === -1 ? "" : p.slice(i);
};

/** Rewrite one root-absolute path for the mirror. */
function rewritePath(path) {
  if (!path.startsWith("/")) return path;
  if (path.startsWith("//")) return path; // protocol-relative, leave alone
  const q = queryOf(path);
  const bare = stripQuery(path);
  // Idempotent: a path that already carries the mirror base is left alone, so a
  // second transform pass over the same text cannot double the prefix.
  if (bare === BASE || bare.startsWith(BASE + "/")) return path;

  if (bare === "/api" || bare.startsWith("/api/")) return API_ORIGIN + bare + q;
  // The hero poster and the demo video live in docs/ and are served by the app
  // under /docs-assets. The mirror has no copy of them (the video is 67 MB), so
  // point those requests at the app rather than shipping a broken image.
  if (bare.startsWith("/docs-assets/")) return API_ORIGIN + bare + q;
  if (bare === "/aws" || bare.startsWith("/aws/")) return API_ORIGIN + bare + q;
  if (bare === "/health" || bare.startsWith("/health/") || bare === "/metrics" || bare === "/docs" || bare === "/redoc" || bare === "/openapi.json") {
    return API_ORIGIN + bare + q;
  }
  if (bare === "/") return BASE + "/" + q;

  for (const [re, dest] of prefixRules) {
    const m = bare.match(re);
    if (m) return BASE + dest.replace("$1", m[1]) + q;
  }
  if (isRoute(bare)) return BASE + "/" + routeMap.get(bare) + q;
  return BASE + bare + q;
}

// --- transforms -----------------------------------------------------------
// GitHub Pages cannot send headers, so the mirror gets its policy through a
// meta tag. It is the app's own directive list with three additions the mirror
// needs: the app origin for the API, the hero poster and the demo video, and
// the analytics beacon. frame-ancestors is omitted because meta CSP ignores it.
const MIRROR_CSP = [
  "default-src 'self'",
  "script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://challenges.cloudflare.com https://static.cloudflareinsights.com",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com data:",
  "img-src 'self' data: blob: https:",
  "connect-src 'self' " + API_ORIGIN + " https://cloudflareinsights.com",
  "frame-src 'self' https://challenges.cloudflare.com",
  "media-src 'self' blob: data: " + API_ORIGIN,
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

function injectCsp(text) {
  if (/http-equiv=["']Content-Security-Policy["']/i.test(text)) return text;
  const tag = `<meta http-equiv="Content-Security-Policy" content="${MIRROR_CSP}">`;
  const head = text.match(/<head[^>]*>/i);
  if (!head) return text;
  const at = head.index + head[0].length;
  return text.slice(0, at) + "\n  " + tag + text.slice(at);
}

function transformHtml(text) {
  // href/src/action attributes, double or single quoted
  text = text.replace(/(\b(?:href|src|action)\s*=\s*)(["'])(\/[^"']*)\2/g, (_m, pre, q, p) => {
    return pre + q + rewritePath(p) + q;
  });
  // srcset: each candidate is "path 1x"
  text = text.replace(/(\bsrcset\s*=\s*)(["'])([^"']*)\2/g, (_m, pre, q, val) => {
    const next = val
      .split(",")
      .map((c) => {
        const parts = c.trim().split(/\s+/);
        parts[0] = rewritePath(parts[0]);
        return parts.join(" ");
      })
      .join(", ");
    return pre + q + next + q;
  });
  // inline scripts and inline styles
  text = transformJsStrings(text);
  text = text.replace(/url\((\s*['"]?)(\/[^)'"\s]+)\1\s*\)/g, (_m, q, p) => `url(${q}${rewritePath(p)}${q})`);
  return injectCsp(text);
}

function transformCss(text) {
  return text.replace(/url\((\s*['"]?)(\/[^)'"\s]+)\1\s*\)/g, (_m, q, p) => `url(${q}${rewritePath(p)}${q})`);
}

function transformJsStrings(text) {
  // "…/path" string literals. Only touch ones that look like URLs we own.
  return text.replace(/(["'`])(\/(?:api|aws|static|assets|js|pages|data|styles|components|services|utils|state|docs-assets|docs|health|metrics)\b[^"'`\s]*)\1/g, (_m, q, p) => {
    return q + rewritePath(p) + q;
  }).replace(/(["'`])(\/(?:copilot_avatar\.jpg|aws_logo\.png|llms\.txt|llms-full\.txt|robots\.txt|sitemap\.xml)\b[^"'`\s]*)\1/g, (_m, q, p) => {
    return q + rewritePath(p) + q;
  }).replace(/(["'`])(\/[a-z0-9-]+)\1/g, (m, q, p) => {
    // a bare route path such as "/architecture" that vercel.json rewrites to a page
    if (!routeMap.has(p)) return m;
    return q + rewritePath(p) + q;
  });
}

// --- copy tree ------------------------------------------------------------
rmSync(outDir, { recursive: true, force: true });
mkdirSync(outDir, { recursive: true });

let files = 0;
let changed = 0;
function walk(dir) {
  for (const name of readdirSync(dir)) {
    const abs = join(dir, name);
    const rel = relative(srcDir, abs);
    const st = statSync(abs);
    if (st.isDirectory()) {
      mkdirSync(join(outDir, rel), { recursive: true });
      walk(abs);
      continue;
    }
    const dest = join(outDir, rel);
    mkdirSync(dirname(dest), { recursive: true });
    const ext = extname(name).toLowerCase();
    if ([".html", ".htm", ".css", ".js", ".mjs", ".json", ".webmanifest", ".svg"].includes(ext)) {
      const before = readFileSync(abs, "utf8");
      const after =
        ext === ".css" ? transformCss(before)
        : ext === ".js" || ext === ".mjs" ? transformJsStrings(before)
        : ext === ".svg" ? transformCss(before)
        : transformHtml(before);
      writeFileSync(dest, after);
      if (after !== before) changed++;
    } else {
      copyFileSync(abs, dest);
    }
    files++;
  }
}
walk(srcDir);

// The mirror has to say what it is. A visitor who lands here from a search result
// sees a page whose dashboard, copilot and buttons are inert, because the API is
// not on this origin and the app's scripts are not the whole story. One line at
// the top, before anything else, naming the live app is the difference between a
// fallback and a page that looks broken.
const MIRROR_NOTICE = `<div id="mirror-notice" style="margin:0;padding:10px 16px;background:#0f172a;color:#e2e8f0;font:14px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;text-align:center">Static mirror of OmniRevive-OS. The interactive app &mdash; the dashboard, the copilot and the live API &mdash; runs at <a href="https://omnirevive-os.onrender.com/" style="color:#7dd3fc">omnirevive-os.onrender.com</a>.</div>`;
const indexPath = join(outDir, "index.html");
if (existsSync(indexPath)) {
  const html = readFileSync(indexPath, "utf8");
  const withNotice = html.replace(/<body([^>]*)>/i, (m, attrs) => `<body${attrs}>\n${MIRROR_NOTICE}`);
  if (withNotice !== html) {
    writeFileSync(indexPath, withNotice);
    console.log("mirror notice added to index.html");
  }
}

// GitHub Pages has no rewrites: a clean URL like /faq only resolves if there is
// a /faq/index.html. The site's own links are rewritten to /pages/*.html, so
// in-site navigation worked, but every shared or crawled clean URL (/faq,
// /benchmarks, /architecture ...) answered 404 on the mirror. Each route now
// gets a directory copy of the page it maps to.
let routeCopies = 0;
for (const [route, dest] of routeMap) {
  const src = join(outDir, dest);
  if (!existsSync(src)) continue;
  const target = join(outDir, route.replace(/^\//, ""), "index.html");
  mkdirSync(dirname(target), { recursive: true });
  copyFileSync(src, target);
  routeCopies++;
}

// GitHub Pages serves 404.html for unknown paths. The frontend ships its own
// 404 page, so keep that one; only fall back to the app shell when a build
// arrives without it.
if (!existsSync(join(outDir, "404.html"))) {
  copyFileSync(join(outDir, "index.html"), join(outDir, "404.html"));
}
writeFileSync(join(outDir, ".nojekyll"), "");

// --- report ---------------------------------------------------------------
const leftover = [];
function scan(dir) {
  for (const name of readdirSync(dir)) {
    const abs = join(dir, name);
    if (statSync(abs).isDirectory()) { scan(abs); continue; }
    const ext = extname(name).toLowerCase();
    if (![".html", ".css", ".js", ".svg"].includes(ext)) continue;
    const text = readFileSync(abs, "utf8");
    // Route names and /api paths inside copy ("see /api/v1/audit/verify, fields ...")
    // are text, not requests. Only directory-shaped paths would break the mirror,
    // and the API origin is checked separately by the workflow.
    for (const m of text.matchAll(/(["'(])(\/(?:static|assets|js|pages|data|styles|components|services|utils|state|docs-assets)\b[^"'`)\s]*)/g)) {
      leftover.push(`${relative(outDir, abs)}: ${m[2].slice(0, 60)}`);
    }
  }
}
scan(outDir);

console.log(`copied ${files} files, rewrote ${changed}, base ${BASE}`);
console.log(`routes mapped from vercel.json: ${routeMap.size}, prefix rules: ${prefixRules.length}`);
if (leftover.length) {
  console.log(`LEFTOVER root-absolute paths: ${leftover.length}`);
  for (const l of leftover.slice(0, 15)) console.log("  " + l);
  process.exitCode = 1;
} else {
  console.log("no root-absolute paths left");
}
