"""The product's tools, served over the Model Context Protocol (ADR-0014, ADR-0015).

- `server`      the MCP server and every tool on it
- `host`        the API's client session to that server, in this process
- `web_search`  web pages, government sites first, behind a cache and a ceiling
- `web_guard`   what is never searched for, and which pages are never shown
- `calculator`  arithmetic, done by code

`python -m agrilok_api.tools` starts the server by itself over stdio.
"""
