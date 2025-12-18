"""
MCP-Powered SQL Agent

This agent uses Azure MCP Server to interact with Azure SQL databases.
It can discover, query, and manage Azure SQL resources through the MCP protocol.
"""

import asyncio
import os
import sys
from typing import Any
from pydantic import BaseModel

from agent_framework import ChatAgent, AgentThread
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import DefaultAzureCredential

# Support both relative and absolute imports
try:
    from ..tools.mcp_tools import AzureMCPClient, MCPToolResult
except ImportError:
    # For standalone execution
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from tools.mcp_tools import AzureMCPClient, MCPToolResult


class SQLResourceInfo(BaseModel):
    """Information about an Azure SQL resource."""

    subscription: str | None = None
    resource_group: str | None = None
    server_name: str | None = None
    database_name: str | None = None


class MCPSQLAgent:
    """
    An agent that uses Azure MCP Server to interact with Azure SQL resources.

    This agent can:
    - Discover Azure SQL servers and databases
    - Get database schemas and metadata
    - Execute management operations via MCP tools
    - Answer questions about Azure SQL configurations
    """

    def __init__(
        self,
        azure_endpoint: str | None = None,
        deployment_name: str | None = None,
        subscription_id: str | None = None,
        resource_group: str | None = None,
        server_name: str | None = None,
    ):
        """
        Initialize the MCP SQL Agent.

        Args:
            azure_endpoint: Azure OpenAI endpoint
            deployment_name: Model deployment name
            subscription_id: Default Azure subscription ID
            resource_group: Default resource group name
            server_name: Default SQL server name
        """
        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = deployment_name or os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"
        )

        # Default Azure context
        self.subscription_id = subscription_id or os.getenv("AZURE_SUBSCRIPTION_ID")
        self.resource_group = resource_group or os.getenv("AZURE_RESOURCE_GROUP")
        self.server_name = server_name or os.getenv("AZURE_SQL_SERVER")

        self._mcp_client: AzureMCPClient | None = None
        self._llm_client: AzureOpenAIChatClient | None = None
        self._tools_description: str | None = None

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self):
        """Start the MCP client and LLM connection."""
        # Start MCP client
        self._mcp_client = AzureMCPClient(
            namespaces=["sql"],
            mode="all",
        )
        await self._mcp_client.start()

        # Cache tools description for the LLM
        tools = await self._mcp_client.list_tools()
        self._tools_description = self._format_tools_for_llm(tools)

        # Initialize LLM client
        self._llm_client = AzureOpenAIChatClient(
            endpoint=self.azure_endpoint,
            deployment_name=self.deployment_name,
            credential=DefaultAzureCredential(),
        )

    async def stop(self):
        """Stop the MCP client."""
        if self._mcp_client:
            await self._mcp_client.stop()
            self._mcp_client = None

    def _format_tools_for_llm(self, tools: list[dict]) -> str:
        """Format MCP tools as a description for the LLM."""
        lines = ["Available Azure SQL MCP Tools:"]
        for tool in tools:
            name = tool.get("name", "")
            desc = tool.get("description", "")[:100]
            params = tool.get("inputSchema", {}).get("required", [])
            lines.append(f"- {name}: {desc}...")
            if params:
                lines.append(f"  Required params: {', '.join(params)}")
        return "\n".join(lines)

    async def discover_resources(self) -> dict[str, Any]:
        """
        Discover available Azure SQL resources.

        Returns:
            Dictionary with discovered servers and databases
        """
        if not self._mcp_client:
            raise RuntimeError("Agent not started. Use 'async with' or call start().")

        discovered = {
            "servers": [],
            "databases": {},
        }

        if self.subscription_id and self.resource_group:
            # List servers
            result = await self._mcp_client.list_sql_servers(
                subscription=self.subscription_id,
                resource_group=self.resource_group,
            )

            if result.success and result.data:
                servers = (
                    result.data if isinstance(result.data, list) else [result.data]
                )
                discovered["servers"] = servers

                # List databases for each server
                for server in servers:
                    server_name = server.get("name", "")
                    if server_name:
                        db_result = await self._mcp_client.list_sql_databases(
                            resource_group=self.resource_group,
                            server=server_name,
                            subscription=self.subscription_id,
                        )
                        if db_result.success and db_result.data:
                            discovered["databases"][server_name] = db_result.data

        return discovered

    async def get_database_info(
        self,
        database_name: str | None = None,
        server_name: str | None = None,
    ) -> MCPToolResult:
        """
        Get detailed information about a database.

        Args:
            database_name: Database name (uses default if not provided)
            server_name: Server name (uses default if not provided)

        Returns:
            MCPToolResult with database details
        """
        if not self._mcp_client:
            raise RuntimeError("Agent not started.")

        return await self._mcp_client.get_database_details(
            resource_group=self.resource_group or "",
            server=server_name or self.server_name or "",
            database=database_name or "",
            subscription=self.subscription_id,
        )

    async def call_mcp_tool(self, tool_name: str, arguments: dict) -> MCPToolResult:
        """
        Call any MCP tool directly.

        Args:
            tool_name: Name of the MCP tool
            arguments: Arguments to pass to the tool

        Returns:
            MCPToolResult with the response
        """
        if not self._mcp_client:
            raise RuntimeError("Agent not started.")

        return await self._mcp_client.call_tool(tool_name, arguments)

    async def ask(self, question: str) -> str:
        """
        Ask a question about Azure SQL resources.

        The agent will use MCP tools to gather information and answer.

        Args:
            question: Natural language question

        Returns:
            Answer string
        """
        if not self._mcp_client or not self._llm_client:
            raise RuntimeError("Agent not started.")

        # Build context for the LLM
        instructions = f"""You are an Azure SQL expert assistant with access to Azure MCP tools.

Current Azure Context:
- Subscription: {self.subscription_id or 'Not set'}
- Resource Group: {self.resource_group or 'Not set'}
- Default Server: {self.server_name or 'Not set'}

{self._tools_description}

When answering questions:
1. Identify which MCP tool(s) would help answer the question
2. Specify the tool name and required parameters
3. If you need to call a tool, respond with JSON: {{"tool": "tool_name", "arguments": {{...}}}}
4. Otherwise, provide a direct answer based on available information
"""

        # Get LLM response
        agent = ChatAgent(
            chat_client=self._llm_client,
            name="MCP SQL Assistant",
            instructions=instructions,
        )

        response = await agent.run(messages=question)
        answer = (
            response.messages[-1].text
            if response.messages
            else "Unable to process question."
        )

        # Check if the LLM wants to call a tool
        if answer.strip().startswith("{") and '"tool"' in answer:
            try:
                import json

                tool_request = json.loads(answer)
                tool_name = tool_request.get("tool")
                arguments = tool_request.get("arguments", {})

                # Add defaults
                if "resource-group" not in arguments and self.resource_group:
                    arguments["resource-group"] = self.resource_group
                if "subscription" not in arguments and self.subscription_id:
                    arguments["subscription"] = self.subscription_id
                if "server" not in arguments and self.server_name:
                    arguments["server"] = self.server_name

                # Call the tool
                result = await self.call_mcp_tool(tool_name, arguments)

                if result.success:
                    # Have LLM interpret the result
                    follow_up = f"Here is the result from {tool_name}:\n{json.dumps(result.data, indent=2)}\n\nPlease summarize this information in a clear, helpful way for the user."
                    final_response = await agent.run(messages=follow_up)
                    return final_response.messages[-1].text
                else:
                    return f"Error calling {tool_name}: {result.error}"

            except (json.JSONDecodeError, KeyError):
                pass  # Not a tool call, return the answer as-is

        return answer

    async def list_tools(self) -> list[dict]:
        """List all available MCP tools."""
        if not self._mcp_client:
            raise RuntimeError("Agent not started.")
        return await self._mcp_client.list_tools()


# Convenience function
async def create_mcp_sql_agent(**kwargs) -> MCPSQLAgent:
    """Create and start an MCP SQL Agent."""
    agent = MCPSQLAgent(**kwargs)
    await agent.start()
    return agent


# Example usage
if __name__ == "__main__":

    async def main():
        print("🤖 MCP SQL Agent Demo")
        print("=" * 50)

        async with MCPSQLAgent() as agent:
            # List available tools
            tools = await agent.list_tools()
            print(f"\n📋 Found {len(tools)} MCP tools")

            sql_tools = [t for t in tools if t["name"].startswith("sql_")]
            print(f"   SQL tools: {len(sql_tools)}")
            for tool in sql_tools[:5]:
                print(f"   - {tool['name']}")

            # Example: Ask a question
            print("\n💬 Asking: 'What SQL tools are available?'")
            answer = await agent.ask(
                "What SQL tools are available and what can they do?"
            )
            print(f"\n📝 Answer:\n{answer}")

    asyncio.run(main())
