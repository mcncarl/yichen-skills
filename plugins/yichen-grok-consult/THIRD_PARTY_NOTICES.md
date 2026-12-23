# Grok Consult notices

The [plugin license](LICENSE) covers the plugin and its own implementation.

## sudoHG/codex-grok-search

- Upstream: https://github.com/sudoHG/codex-grok-search
- License: MIT
- Usage in this repo (`yichen-grok-consult`):
  - Referenced the public architecture of invoking the official Grok Build CLI from Codex in an isolated non-Git workspace.
  - Reinforced the boundary that Grok should receive search tools without access to the user's current repository, browser cookies, local shell, or unrelated credentials.
- What was copied:
  - No upstream source code is vendored in this repository.
  - The MCP server, transcript verification, URL extraction, Snowflake timestamp decoder, and Codex plugin packaging are independently implemented here.

## xAI Grok Build CLI

- Official documentation: https://docs.x.ai/build/overview
- Usage in this repo (`yichen-grok-consult`): external runtime dependency for native `x_search`, `web_search`, and `web_fetch`.
- What is included:
  - No Grok Build binary, xAI credential, authentication file, or xAI source code is included.
  - Users install and authenticate the CLI separately under xAI's current terms and documentation.
