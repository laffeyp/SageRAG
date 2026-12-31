"""Run the MCP server: `python -m sagerag.server --signals-out PATH`."""

from sagerag.server.app import main

if __name__ == "__main__":
    raise SystemExit(main())
