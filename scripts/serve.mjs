// Local static server that behaves like Cloudflare Pages for this site:
// clean URLs (/privacy -> privacy.html), 404.html with status 404, _headers and
// _redirects not served, and the path rules from _headers (CSP included; a
// header set by several matching rules is joined with commas, as on Pages), so tests
// see production headers.
// Text files are compressed like on the CDN (brotli or gzip), so Lighthouse
// measures roughly what visitors download.
//
//   node scripts/serve.mjs [root=dist] [port=4173]
import { createServer } from "node:http";
import { createBrotliCompress, createGzip, constants } from "node:zlib";
import { readFileSync, statSync, createReadStream } from "node:fs";
import { extname, join, normalize, resolve, sep } from "node:path";

const root = resolve(process.argv[2] || "dist");
const port = Number(process.argv[3] || process.env.PORT || 4173);

const types = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".xml": "application/xml; charset=utf-8",
  ".json": "application/json",
  ".jpg": "image/jpeg",
  ".png": "image/png",
  ".avif": "image/avif",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
};

// Parse _headers: a rule line starts at column 0, header lines are indented.
// Host-specific rules (https://...) and "! Header" removals do not apply locally.
const rules = [];
let current = null;
for (const line of readFileSync(join(root, "_headers"), "utf8").split("\n")) {
  if (!line.trim() || line.trim().startsWith("#")) continue;
  if (!/^\s/.test(line)) {
    current = line.startsWith("http") ? null : { pattern: line.trim(), headers: [] };
    if (current) rules.push(current);
    continue;
  }
  const text = line.trim();
  if (!current || text.startsWith("!")) continue;
  const at = text.indexOf(":");
  current.headers.push([text.slice(0, at).trim(), text.slice(at + 1).trim()]);
}
const toRegExp = (pattern) =>
  new RegExp("^" + pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$");
for (const rule of rules) rule.re = toRegExp(rule.pattern);

const isFile = (path) => {
  try {
    return statSync(path).isFile();
  } catch {
    return false;
  }
};

// Pages reads these files as configuration and does not publish them.
const config = new Set(["/_headers", "/_redirects"]);

function locate(pathname) {
  if (config.has(pathname)) return null;
  const clean = normalize(decodeURIComponent(pathname));
  const base = join(root, clean);
  if (!base.startsWith(root + sep) && base !== root) return null;
  if (clean.endsWith("/") || clean.endsWith(sep)) return isFile(join(base, "index.html")) ? join(base, "index.html") : null;
  if (isFile(base)) return base;
  if (isFile(base + ".html")) return base + ".html";
  return null;
}

createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  let file;
  try {
    file = locate(url.pathname);
  } catch {
    file = null;
  }
  // Pages serves /privacy for privacy.html and redirects the .html form.
  if (file && url.pathname.endsWith(".html") && !url.pathname.endsWith("/index.html")) {
    res.writeHead(308, { Location: url.pathname.slice(0, -5) });
    return res.end();
  }
  const status = file ? 200 : 404;
  if (!file) file = join(root, "404.html");
  for (const rule of rules) {
    if (!rule.re.test(url.pathname)) continue;
    for (const [name, value] of rule.headers) {
      const before = res.getHeader(name);
      res.setHeader(name, before ? `${before}, ${value}` : value);
    }
  }
  // Pages never lets a missing file be cached, whatever _headers says about its folder.
  if (status === 404) res.setHeader("Cache-Control", "no-store");
  // Locally there is no TLS, so this directive would only produce console noise.
  const csp = res.getHeader("Content-Security-Policy");
  if (csp) res.setHeader("Content-Security-Policy", String(csp).replace(/;\s*upgrade-insecure-requests/, ""));
  const type = types[extname(file)] || "application/octet-stream";
  res.setHeader("Content-Type", type);
  const accept = String(req.headers["accept-encoding"] || "");
  const text = /^(text\/|application\/(json|xml)|image\/svg)/.test(type);
  const encoder = !text ? null : /\bbr\b/.test(accept)
    ? ["br", () => createBrotliCompress({ params: { [constants.BROTLI_PARAM_QUALITY]: 11 } })]
    : /\bgzip\b/.test(accept) ? ["gzip", () => createGzip({ level: 9 })] : null;
  if (text) res.setHeader("Vary", "Accept-Encoding");
  if (encoder) res.setHeader("Content-Encoding", encoder[0]);
  res.writeHead(status);
  if (req.method === "HEAD") return res.end();
  const stream = createReadStream(file);
  (encoder ? stream.pipe(encoder[1]()) : stream).pipe(res);
}).listen(port, "127.0.0.1", () => console.log(`Serving ${root} on http://localhost:${port}`));
