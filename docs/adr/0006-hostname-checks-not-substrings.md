# 0006: URL Decisions Use Parsed Hostnames, Never Substrings

Any branch that depends on where a URL points (cookie attachment, mirror rewriting, skipping app-store links, choosing an error hint, test fixtures that fake DNS) compares the **parsed hostname** with an exact or dot-suffix match through `angel.net.is_allowed_hostname`, or an equivalent `URL.origin` comparison in TypeScript. Checks such as `"youtube.com" in url` or `href.startsWith("https://site")` are not used, because `https://youtube.com.example/` and `https://site.example/?ref=youtube.com` both pass them.

- **Considered Options:** Keep substring checks where the branch is not a security boundary (an error message, a skip filter), since every outbound request is still validated by `angel/net.py`. Rejected: the same pattern copied into a boundary becomes a bypass, and a reader cannot tell the two cases apart at a glance.
- **Consequences:** GitHub code scanning (CodeQL default setup) runs on every pull request and flags `incomplete-url-substring-sanitization`; such an alert is fixed, not dismissed. Each fix carries a regression test with a URL that mentions the host without being it.
