// Post-build step: allow exactly the inline <script> and <style> blocks Astro emits, by hash.
//
// Astro islands ship a small inline loader (<script>) and an inline `astro-island{display:contents}`
// rule (<style>). Rather than open the policy with 'unsafe-inline', this script hashes every inline
// block in dist/**/*.html and writes those hashes into the CSP line of dist/_headers. Anything not
// built by us stays blocked. It also fails the build on inline event handlers and style="" attributes,
// which hashes cannot allow; components set dynamic values through CSSOM instead.
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = fileURLToPath(new URL('../dist/', import.meta.url));

function* htmlFiles(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* htmlFiles(path);
    else if (entry.name.endsWith('.html')) yield path;
  }
}

const sha = (text) => `'sha256-${createHash('sha256').update(text, 'utf8').digest('base64')}'`;
const scripts = new Set();
const styles = new Set();
const problems = [];

for (const file of htmlFiles(dist)) {
  const html = readFileSync(file, 'utf8');
  // End tags may carry whitespace or junk before '>' (`</script >`); HTML still closes the element there.
  for (const [, attrs, body] of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\b[^>]*>/gi)) {
    if (/\bsrc\s*=/i.test(attrs)) continue;
    if (/\btype\s*=\s*["']?application\/(ld\+)?json\b/i.test(attrs)) continue;
    scripts.add(sha(body));
  }
  for (const [, body] of html.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style\b[^>]*>/gi)) styles.add(sha(body));
  // Attributes only: look inside tags, not in text. Script and style bodies go first, so code such as
  // `a<b ...>` inside them is never read as a tag.
  const markup = html
    .replace(/<script\b[^>]*>[\s\S]*?<\/script\b[^>]*>/gi, '')
    .replace(/<style\b[^>]*>[\s\S]*?<\/style\b[^>]*>/gi, '');
  for (const [tag] of markup.matchAll(/<[a-z][^>]*>/gi)) {
    if (/\sstyle\s*=/i.test(tag)) problems.push(`${file}: style attribute in ${tag.slice(0, 80)}`);
    if (/\son[a-z]+\s*=/i.test(tag)) problems.push(`${file}: inline event handler in ${tag.slice(0, 80)}`);
  }
}

if (problems.length) {
  console.error(`[csp] the CSP would block these:\n${problems.join('\n')}`);
  process.exit(1);
}

const headersPath = join(dist, '_headers');
const headers = readFileSync(headersPath, 'utf8');
const policyLine = /^(\s+Content-Security-Policy: .*)$/m;
const match = headers.match(policyLine);
if (!match) {
  console.error('[csp] no Content-Security-Policy line in dist/_headers');
  process.exit(1);
}
const add = (policy, directive, hashes) => {
  if (!hashes.size) return policy;
  const re = new RegExp(`${directive} 'self'(;|$)`);
  if (!re.test(policy)) throw new Error(`[csp] expected "${directive} 'self'" in the policy`);
  return policy.replace(re, `${directive} 'self' ${[...hashes].sort().join(' ')}$1`);
};
const policy = add(add(match[1], 'script-src', scripts), 'style-src', styles);
writeFileSync(headersPath, headers.replace(policyLine, policy));
console.log(`[csp] ${scripts.size} inline script hash(es), ${styles.size} inline style hash(es) written to dist/_headers`);
