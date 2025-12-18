"""
Azure MCP Server Integration Tools

This module provides tools for integrating with Azure MCP Server
using the Model Context Protocol (MCP) for SQL operations.
"""

import asyncio
import json
import subprocess
import sys
from typing import Any
from dataclasses import dataclass


@dataclass
class MCPToolResult:
    """Result from an MCP tool call."""

    success: bool
    data: Any = None
    error: str | None = None


class AzureMCPClient:
    """
    Client for interacting with Azure MCP Server via stdio transport.

    This client spawns the azmcp process and communicates via JSON-RPC
    over stdin/stdout, which is the standard MCP protocol.
    """

    def __init__(
        self,
        azmcp_path: str = "azmcp",
        namespaces: list[str] | None = None,
        mode: str = "all",
        debug: bool = False,
    ):
        """
        Initialize the Azure MCP Client.

        Args:
            azmcp_path: Path to azmcp executable
            namespaces: List of Azure namespaces to expose (e.g., ['sql', 'storage'])
            mode: Mode for the MCP server ('single', 'namespace', 'all')
            debug: Enable debug logging
        """
        self.azmcp_path = azmcp_path
        self.namespaces = namespaces or ["sql"]
        self.mode = mode
        self.debug = debug
        self._process: subprocess.Popen | None = None
        self._request_id = 0
        self._tools_cache: list[dict] | None = None

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self):
        """Start the MCP server process."""
        cmd = [
            self.azmcp_path,
            "server",
            "start",
            "--transport",
            "stdio",
            "--mode",
            self.mode,
        ]

        for ns in self.namespaces:
            cmd.extend(["--namespace", ns])

        if self.debug:
            cmd.append("--debug")

        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if not self.debug else None,
            text=True,
            bufsize=1,
        )

        # Initialize MCP connection
        await self._initialize()

    async def stop(self):
        """Stop the MCP server process."""
        if self._process:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None

    def _next_id(self) -> int:
        """Get next request ID."""
        self._request_id += 1
        return self._request_id

    async def _send_request(self, method: str, params: dict | None = None) -> dict:
        """Send a JSON-RPC request to the MCP server."""
        if not self._process or not self._process.stdin or not self._process.stdout:
            raise RuntimeError("MCP server not started")

        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params:
            request["params"] = params

        # Send request
        request_str = json.dumps(request) + "\n"
        self._process.stdin.write(request_str)
        self._process.stdin.flush()

        # Read response
        response_str = await asyncio.get_event_loop().run_in_executor(
            None, self._process.stdout.readline
        )

        if not response_str:
            raise RuntimeError("No response from MCP server")

        return json.loads(response_str)

    async def _initialize(self):
        """Initialize the MCP connection."""
        response = await self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "MultiAgentSQLOrchestrator", "version": "1.0.0"},
            },
        )

        if "error" in response:
            raise RuntimeError(f"Failed to initialize MCP: {response['error']}")

        # Send initialized notification
        await self._send_request("notifications/initialized", {})

    async def list_tools(self) -> list[dict]:
        """List available MCP tools."""
        if self._tools_cache:
            return self._tools_cache

        response = await self._send_request("tools/list", {})

        if "error" in response:
            raise RuntimeError(f"Failed to list tools: {response['error']}")

        self._tools_cache = response.get("result", {}).get("tools", [])
        return self._tools_cache

    async def call_tool(
        self, name: str, arguments: dict | None = None
    ) -> MCPToolResult:
        """
        Call an MCP tool.

        Args:
            name: Tool name (e.g., 'sql_db_list')
            arguments: Tool arguments

        Returns:
            MCPToolResult with the response
        """
        response = await self._send_request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )

        if "error" in response:
            return MCPToolResult(
                success=False,
                error=response["error"].get("message", str(response["error"])),
            )

        result = response.get("result", {})
        content = result.get("content", [])

        # Extract text content
        if content and isinstance(content, list):
            text_content = next(
                (c.get("text") for c in content if c.get("type") == "text"), None
            )
            if text_content:
                try:
                    data = json.loads(text_content)
                    return MCPToolResult(success=True, data=data)
                except json.JSONDecodeError:
                    return MCPToolResult(success=True, data=text_content)

        return MCPToolResult(success=True, data=result)

    # SQL-specific convenience methods

    async def list_sql_servers(
        self,
        subscription: str,
        resource_group: str,
    ) -> MCPToolResult:
        """List SQL servers in a resource group."""
        return await self.call_tool(
            "sql_server_list",
            {
                "subscription": subscription,
                "resource-group": resource_group,
            },
        )

    async def list_sql_databases(
        self,
        resource_group: str,
        server: str,
        subscription: str | None = None,
    ) -> MCPToolResult:
        """List databases in a SQL server."""
        args = {
            "resource-group": resource_group,
            "server": server,
        }
        if subscription:
            args["subscription"] = subscription
        return await self.call_tool("sql_db_list", args)

    async def get_database_details(
        self,
        resource_group: str,
        server: str,
        database: str,
        subscription: str | None = None,
    ) -> MCPToolResult:
        """Get details of a specific database."""
        args = {
            "resource-group": resource_group,
            "server": server,
            "database": database,
        }
        if subscription:
            args["subscription"] = subscription
        return await self.call_tool("sql_db_show", args)

    async def list_firewall_rules(
        self,
        resource_group: str,
        server: str,
        subscription: str | None = None,
    ) -> MCPToolResult:
        """List firewall rules for a SQL server."""
        args = {
            "resource-group": resource_group,
            "server": server,
        }
        if subscription:
            args["subscription"] = subscription
        return await self.call_tool("sql_server_firewall-rule_list", args)

    async def create_firewall_rule(
        self,
        resource_group: str,
        server: str,
        rule_name: str,
        start_ip: str,
        end_ip: str,
        subscription: str | None = None,
    ) -> MCPToolResult:
        """Create a firewall rule for a SQL server."""
        args = {
            "resource-group": resource_group,
            "server": server,
            "firewall-rule-name": rule_name,
            "start-ip-address": start_ip,
            "end-ip-address": end_ip,
        }
        if subscription:
            args["subscription"] = subscription
        return await self.call_tool("sql_server_firewall-rule_create", args)


# Convenience function for quick usage
async def get_mcp_client(**kwargs) -> AzureMCPClient:
    """Create and start an MCP client."""
    client = AzureMCPClient(**kwargs)
    await client.start()
    return client


# Example usage
if __name__ == "__main__":

    async def main():
        print("Testing Azure MCP Client...")

        async with AzureMCPClient(debug=True) as client:
            # List available tools
            print("\n📋 Available MCP Tools:")
            tools = await client.list_tools()
            for tool in tools[:5]:
                print(f"  - {tool['name']}: {tool.get('description', '')[:60]}...")

            print(f"\n  ... and {len(tools) - 5} more tools")

    asyncio.run(main())
