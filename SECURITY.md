# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| Planning (main) | :white_check_mark: |

## Reporting a Vulnerability

Metem is a Discord bot for FFXIV static raid groups. If you discover a security issue (for example, improper handling of bot tokens, sensitive user data, or Discord API credentials), please:

1. **Do not** open a public GitHub issue for the vulnerability.
2. Contact the maintainer directly through GitHub or the repository contact information.
3. Include steps to reproduce, the impact, and any suggested fix.

We will acknowledge your report within 7 business days and work with you on a resolution before any public disclosure.

## Security best practices for contributors

- Never commit bot tokens, API keys, or secrets. Use environment variables (`.env`, never committed).
- Add `.env` to `.gitignore` (already present).
- Rotate any credentials that may have been accidentally exposed.