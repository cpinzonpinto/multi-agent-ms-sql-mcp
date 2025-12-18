"""
MCP Client Package

This package provides MCP clients for connecting to custom MCP servers.

Available modules:
- mssql_mcp_client: Client for the custom MSSQL MCP server
"""

from .mssql_mcp_client import MSSQLMCPClient, MCPToolResult

__all__ = ["MSSQLMCPClient", "MCPToolResult"]
