#!/usr/bin/env python3
"""
Standalone MCP MSSQL Test Script

This script tests the custom MCP Server without going through the problematic
src package imports.

Usage:
    python examples/test_mcp_standalone.py
"""

import asyncio
import json
import os
import sys
import subprocess
from dataclasses import dataclass
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()


@dataclass
class MCPToolResult:
    """Result from an MCP tool call."""

    success: bool
    data: Any = None
    error: Optional[str] = None


class MSSQLMCPClientStandalone:
    """Standalone MCP client for testing."""

    def __init__(self, server_script: str = None):
        """Initialize the MCP client."""
        self.server_script = server_script or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
            "mcp_server",
            "mssql_mcp_server.py",
        )
        self.process: Optional[subprocess.Popen] = None
        self._request_id = 0

    async def __aenter__(self):
        """Start the MCP server."""
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Stop the MCP server."""
        await self.stop()

    async def start(self):
        """Start the MCP server as a subprocess."""
        python_path = sys.executable

        # Start the server
        self.process = subprocess.Popen(
            [python_path, self.server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        # Wait a bit for server to initialize
        await asyncio.sleep(0.5)

        # Initialize the connection
        await self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "1.0.0"},
            },
        )

    async def stop(self):
        """Stop the MCP server."""
        if self.process:
            self.process.terminate()
            self.process.wait()
            self.process = None

    async def _send_request(self, method: str, params: dict = None) -> dict:
        """Send a JSON-RPC request to the MCP server."""
        if not self.process:
            raise RuntimeError("MCP server not started")

        self._request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }

        # Send request
        request_str = json.dumps(request) + "\n"
        self.process.stdin.write(request_str)
        self.process.stdin.flush()

        # Read response
        response_str = self.process.stdout.readline()
        if not response_str:
            # Check for errors
            stderr = self.process.stderr.read() if self.process.stderr else ""
            raise RuntimeError(f"No response from MCP server. Stderr: {stderr}")

        return json.loads(response_str)

    async def list_tools(self) -> list:
        """List available tools from the MCP server."""
        response = await self._send_request("tools/list")
        if "result" in response:
            return response["result"].get("tools", [])
        elif "error" in response:
            raise RuntimeError(f"Error: {response['error']}")
        return []

    async def call_tool(self, tool_name: str, arguments: dict = None) -> MCPToolResult:
        """Call a tool on the MCP server."""
        response = await self._send_request(
            "tools/call", {"name": tool_name, "arguments": arguments or {}}
        )

        if "result" in response:
            content = response["result"].get("content", [])
            if content and len(content) > 0:
                text = content[0].get("text", "{}")
                try:
                    data = json.loads(text)
                    if isinstance(data, dict) and data.get("success") is False:
                        return MCPToolResult(
                            success=False, error=data.get("error", "Unknown error")
                        )
                    return MCPToolResult(success=True, data=data)
                except json.JSONDecodeError:
                    return MCPToolResult(success=True, data=text)
            return MCPToolResult(success=True, data=None)
        elif "error" in response:
            return MCPToolResult(success=False, error=str(response["error"]))
        return MCPToolResult(success=False, error="Unknown response format")

    async def connect(self, server: str, database: str) -> MCPToolResult:
        """Connect to a database."""
        return await self.call_tool(
            "mssql_connect", {"server": server, "database": database}
        )

    async def list_tables(self, schema: str = None) -> MCPToolResult:
        """List all tables in the database."""
        args = {}
        if schema:
            args["schema"] = schema
        return await self.call_tool("mssql_list_tables", args)

    async def execute_query(self, query: str) -> MCPToolResult:
        """Execute a SQL query."""
        return await self.call_tool("mssql_execute_query", {"query": query})

    async def get_database_info(self) -> MCPToolResult:
        """Get database information."""
        return await self.call_tool("mssql_get_database_info")


async def test_mcp_server():
    """Test the custom MCP server."""
    print("=" * 70)
    print("🧪 Testing Custom MSSQL MCP Server")
    print("=" * 70)

    try:
        async with MSSQLMCPClientStandalone() as client:
            # Test 1: List tools
            print("\n📋 Available MCP Tools:")
            tools = await client.list_tools()
            for tool in tools:
                print(f"   • {tool['name']}: {tool.get('description', '')[:60]}...")

            # Test 2: Connect to database
            server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
            database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

            print(f"\n🔌 Connecting to {server}/{database}...")
            result = await client.connect(server, database)

            if result.success:
                print("   ✅ Connected successfully!")

                # Test 3: Get database info
                print("\n📊 Database Info:")
                info = await client.get_database_info()
                if info.success:
                    print(f"   {json.dumps(info.data, indent=4)}")
                else:
                    print(f"   ❌ Error: {info.error}")

                # Test 4: List tables
                print("\n📋 Tables:")
                tables = await client.list_tables()
                if tables.success:
                    for t in tables.data.get("tables", [])[:10]:
                        print(f"   • {t.get('schema', 'dbo')}.{t['name']}")
                else:
                    print(f"   ❌ Error: {tables.error}")

                # Test 5: Execute a simple query
                print("\n🔍 Testing Query Execution:")
                query_result = await client.execute_query(
                    "SELECT COUNT(*) as total FROM INFORMATION_SCHEMA.TABLES"
                )
                if query_result.success:
                    print(f"   Result: {query_result.data}")
                else:
                    print(f"   ❌ Error: {query_result.error}")
            else:
                print(f"   ❌ Connection failed: {result.error}")

            print("\n✅ MCP Server test complete!")
            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def main():
    """Main entry point."""
    print("╔══════════════════════════════════════════════════════════════════════╗")
    print("║         Standalone MCP MSSQL Server Test                              ║")
    print("╚══════════════════════════════════════════════════════════════════════╝")

    # Check prerequisites
    print("\n🔍 Checking prerequisites...")

    try:
        import pyodbc

        print(f"   ✅ pyodbc {pyodbc.version}")
        drivers = pyodbc.drivers()
        if "ODBC Driver 18 for SQL Server" in drivers:
            print(f"   ✅ ODBC Driver 18 for SQL Server")
        else:
            print(f"   ❌ ODBC Driver 18 for SQL Server not found")
            print(f"      Available drivers: {drivers}")
            return
    except ImportError as e:
        print(f"   ❌ pyodbc not available: {e}")
        return

    # Check Azure CLI login
    try:
        result = subprocess.run(
            ["az", "account", "show", "--query", "name", "-o", "tsv"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            print(f"   ✅ Azure CLI: {result.stdout.strip()}")
        else:
            print("   ⚠️  Azure CLI not logged in (may need to run 'az login')")
    except Exception as e:
        print(f"   ⚠️  Azure CLI check failed: {e}")

    # Check server script exists
    script_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "src",
        "mcp_server",
        "mssql_mcp_server.py",
    )
    if os.path.exists(script_path):
        print(f"   ✅ MCP Server script found")
    else:
        print(f"   ❌ MCP Server script not found at {script_path}")
        return

    # Run test
    await test_mcp_server()


if __name__ == "__main__":
    asyncio.run(main())
