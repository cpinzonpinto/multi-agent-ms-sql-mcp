#!/usr/bin/env python3
"""
MCP Client for Custom MSSQL Server

This client connects to the custom MSSQL MCP Server and provides
a clean interface for agents to use SQL query tools.
"""

import asyncio
import json
import subprocess
import sys
import os
from typing import Any, Optional
from dataclasses import dataclass


@dataclass
class MCPToolResult:
    """Result from an MCP tool call."""

    success: bool
    data: Any
    error: Optional[str] = None


class MSSQLMCPClient:
    """
    Client for the custom MSSQL MCP Server.

    This client starts the MCP server as a subprocess and communicates
    via stdio, allowing agents to use SQL query tools.

    Usage:
        async with MSSQLMCPClient() as client:
            # Connect to database
            result = await client.connect("server.database.windows.net", "mydb")

            # List tables
            tables = await client.list_tables()

            # Execute query
            result = await client.execute_query("SELECT COUNT(*) FROM Products")
    """

    def __init__(self, server_script: Optional[str] = None):
        """
        Initialize the client.

        Args:
            server_script: Path to the MCP server script. If not provided,
                          uses the default location relative to this file.
        """
        if server_script:
            self.server_script = server_script
        else:
            # Default to sibling directory
            self.server_script = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "mcp_server",
                "mssql_mcp_server.py",
            )

        self.process: Optional[subprocess.Popen] = None
        self.request_id = 0
        self._tools_cache = None

    async def __aenter__(self):
        """Start the MCP server and initialize."""
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Stop the MCP server."""
        await self.stop()

    async def start(self):
        """Start the MCP server subprocess."""
        if self.process:
            return

        # Find Python executable
        python_exe = sys.executable

        self.process = subprocess.Popen(
            [python_exe, self.server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        # Initialize the connection
        response = await self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mssql-agent-client", "version": "1.0.0"},
            },
        )

        # Send initialized notification
        await self._send_notification("initialized", {})

        return response

    async def stop(self):
        """Stop the MCP server subprocess."""
        if self.process:
            # Disconnect from database first
            try:
                await self.disconnect()
            except:
                pass

            self.process.terminate()
            self.process.wait(timeout=5)
            self.process = None

    async def _send_request(self, method: str, params: dict) -> dict:
        """Send a JSON-RPC request and wait for response."""
        if not self.process:
            raise RuntimeError("MCP server not started")

        self.request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
            "params": params,
        }

        # Send request
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()

        # Read response
        response_line = self.process.stdout.readline()
        if not response_line:
            raise RuntimeError("No response from MCP server")

        response = json.loads(response_line)

        if "error" in response:
            raise RuntimeError(f"MCP Error: {response['error']}")

        return response.get("result", {})

    async def _send_notification(self, method: str, params: dict):
        """Send a JSON-RPC notification (no response expected)."""
        if not self.process:
            raise RuntimeError("MCP server not started")

        notification = {"jsonrpc": "2.0", "method": method, "params": params}

        self.process.stdin.write(json.dumps(notification) + "\n")
        self.process.stdin.flush()

    async def list_tools(self) -> list:
        """List available tools from the MCP server."""
        if self._tools_cache:
            return self._tools_cache

        result = await self._send_request("tools/list", {})
        self._tools_cache = result.get("tools", [])
        return self._tools_cache

    async def call_tool(self, name: str, arguments: dict = None) -> MCPToolResult:
        """
        Call a tool on the MCP server.

        Args:
            name: Tool name
            arguments: Tool arguments

        Returns:
            MCPToolResult with the result
        """
        result = await self._send_request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )

        # Parse the content
        content = result.get("content", [])
        if content and len(content) > 0:
            text = content[0].get("text", "{}")
            data = json.loads(text)
            return MCPToolResult(
                success=data.get("success", False), data=data, error=data.get("error")
            )

        return MCPToolResult(success=False, data={}, error="No content in response")

    # Convenience methods that wrap tool calls

    async def connect(
        self,
        server: str,
        database: str,
        authentication: str = "azure_ad",
        username: str = None,
        password: str = None,
    ) -> MCPToolResult:
        """
        Connect to a SQL Server database.

        Args:
            server: SQL Server hostname
            database: Database name
            authentication: "azure_ad" or "sql_auth"
            username: SQL username (for sql_auth)
            password: SQL password (for sql_auth)
        """
        args = {
            "server": server,
            "database": database,
            "authentication": authentication,
        }
        if username:
            args["username"] = username
        if password:
            args["password"] = password

        return await self.call_tool("mssql_connect", args)

    async def list_schemas(self) -> MCPToolResult:
        """List all schemas in the connected database."""
        return await self.call_tool("mssql_list_schemas")

    async def list_tables(self, schema: str = None) -> MCPToolResult:
        """List tables, optionally filtered by schema."""
        args = {}
        if schema:
            args["schema"] = schema
        return await self.call_tool("mssql_list_tables", args)

    async def get_table_schema(
        self, table_name: str, schema: str = "dbo"
    ) -> MCPToolResult:
        """Get the column definitions of a table."""
        return await self.call_tool(
            "mssql_get_table_schema", {"table_name": table_name, "schema": schema}
        )

    async def get_sample_data(
        self, table_name: str, schema: str = "dbo", limit: int = 5
    ) -> MCPToolResult:
        """Get sample rows from a table."""
        return await self.call_tool(
            "mssql_get_sample_data",
            {"table_name": table_name, "schema": schema, "limit": limit},
        )

    async def execute_query(self, query: str, max_rows: int = 100) -> MCPToolResult:
        """Execute a SELECT query."""
        return await self.call_tool(
            "mssql_execute_query", {"query": query, "max_rows": max_rows}
        )

    async def get_database_info(self) -> MCPToolResult:
        """Get information about the connected database."""
        return await self.call_tool("mssql_get_database_info")

    async def disconnect(self) -> MCPToolResult:
        """Disconnect from the database."""
        return await self.call_tool("mssql_disconnect")

    def get_tools_for_agent(self) -> list:
        """
        Get tool definitions formatted for use with an AI agent.

        Returns a list of tool definitions that can be passed to an LLM
        for function calling.
        """
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["inputSchema"],
                },
            }
            for tool in (self._tools_cache or [])
        ]


# For testing
async def main():
    """Test the MSSQL MCP Client."""
    print("Testing MSSQL MCP Client...")

    async with MSSQLMCPClient() as client:
        # List tools
        tools = await client.list_tools()
        print(f"\n✅ Connected to MSSQL MCP Server")
        print(f"📋 Available tools ({len(tools)}):")
        for tool in tools:
            print(f"   • {tool['name']}: {tool['description'][:50]}...")

        # Try to connect (will fail without pyodbc but shows the flow)
        print("\n🔌 Testing connection (requires pyodbc)...")
        result = await client.connect(
            server="sqlservicdemo.database.windows.net", database="az-sql-demo"
        )

        if result.success:
            print(f"   ✅ Connected: {result.data}")

            # List tables
            tables_result = await client.list_tables()
            if tables_result.success:
                print(f"\n📊 Tables: {tables_result.data}")
        else:
            print(f"   ❌ Connection failed: {result.error}")
            print("   💡 Install pyodbc: pip install pyodbc")


if __name__ == "__main__":
    asyncio.run(main())
