# 0004: Static Website Driven by Build-Time AST Catalog Generation

The companion bilingual Astro site publishes zero live backend APIs and relies on a deterministic Python **Catalog Generator** (`tools/website-data-generator/generate.py`) that extracts command metadata, OAuth2 permission bitmasks, version constants, and bilingual changelog entries directly from repository source files at build time.

- **Considered Options:** Hand-maintained site JSON or a dynamic bot-hosted dashboard reading SQLite over HTTP. Hand-edited catalogs drift whenever cogs change; a live dashboard widens the attack surface and leaks host metrics or member state.
- **Consequences:** Any mismatch between registered Discord commands, changelog entries, and site data fails CI immediately via `--check`, while production hosting remains a pure CSP-hardened CDN static deployment.
