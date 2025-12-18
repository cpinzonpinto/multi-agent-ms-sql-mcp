"""
Custom MCP Server Package

This package provides a custom MCP server for MS SQL database queries.
Azure MCP Server does not provide query execution tools for MS SQL,
so this fills that gap.

Available modules:
- mssql_mcp_server: The MCP server implementation
"""

from .mssql_mcp_server import MSSQLMCPServer

__all__ = ["MSSQLMCPServer"]
