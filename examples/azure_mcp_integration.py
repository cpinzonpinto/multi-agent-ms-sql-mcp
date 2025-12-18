#!/usr/bin/env python3
"""
Azure MCP Server Integration Example

This example demonstrates how to use the Azure MCP Server for SQL operations
with the Multi-Agent SQL solution.

The Azure MCP Server provides:
- SQL database operations (list servers, databases, execute queries)
- Azure resource management
- Authentication via Azure Identity

Prerequisites:
1. Install Azure MCP Server extension in VS Code, or
2. Self-host Azure MCP Server (see azure_mcp_server_setup.py)
"""

import asyncio
import os
from dotenv import load_dotenv

from agent_framework import ChatAgent, MCPStreamableHTTPTool
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import DefaultAzureCredential


async def example_with_vscode_mcp():
    """
    Example using Azure MCP Server through VS Code extension.

    When you have the Azure MCP Server extension installed in VS Code,
    it automatically provides MCP tools for Azure operations.
    """
    print("=" * 60)
    print("Example: Using Azure MCP Server via VS Code Extension")
    print("=" * 60)

    # This example assumes the Azure MCP Server extension is installed
    # The tools are automatically available in VS Code's agent mode

    print(
        """
    When using VS Code with the Azure MCP Server extension:
    
    1. Open VS Code and ensure the extension is installed
    2. Open GitHub Copilot Chat in Agent mode
    3. Ask questions like:
       - "List my Azure SQL databases"
       - "Show me the schema of database X"
       - "Query my SQL database for customer counts"
    
    The Azure MCP Server will handle:
    - Authentication via Azure CLI/Azure Identity
    - Database operations
    - Query execution
    """
    )


async def example_with_hosted_mcp():
    """
    Example using a self-hosted or remote Azure MCP Server.
    """
    print("=" * 60)
    print("Example: Using Hosted Azure MCP Server")
    print("=" * 60)

    load_dotenv()

    # Configure Azure OpenAI
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")

    # MCP Server URL (if self-hosted)
    mcp_url = os.getenv("AZURE_MCP_SERVER_URL", "http://localhost:5000")

    instructions = """You are a helpful SQL assistant that can query Azure SQL databases.

Use the available MCP tools to:
1. List available databases
2. Get database schema information  
3. Generate and suggest SQL queries

Always explain what data is available before generating queries.
"""

    try:
        async with MCPStreamableHTTPTool(
            name="Azure SQL MCP",
            url=mcp_url,
            description="Azure MCP Server for SQL operations",
        ) as mcp_tool:

            chat_client = AzureOpenAIChatClient(
                endpoint=endpoint,
                deployment_name=deployment,
                credential=DefaultAzureCredential(),
            )

            async with ChatAgent(
                chat_client=chat_client,
                name="SQLAssistant",
                instructions=instructions,
                tools=mcp_tool,
            ) as agent:

                # Example query
                question = "What databases are available and what tables do they have?"
                print(f"\n🔍 Question: {question}")

                result = await agent.run(question)
                print(f"\n📊 Response:\n{result.text}")

    except Exception as e:
        print(f"\n❌ Error connecting to MCP Server: {e}")
        print("\nMake sure the Azure MCP Server is running and accessible.")


async def example_direct_azure_sql_tools():
    """
    Example using Azure MCP SQL tools directly.

    This example shows how to call the Azure MCP SQL tools
    that are available through the Azure MCP Server.
    """
    print("=" * 60)
    print("Example: Direct Azure SQL Tool Calls")
    print("=" * 60)

    print(
        """
    Available Azure MCP SQL commands:
    
    1. sql_server_list - List SQL servers in a resource group
       Parameters: subscription, resource-group
    
    2. sql_db_list - List databases in a SQL server
       Parameters: resource-group, server
    
    3. sql_db_show - Get database details
       Parameters: resource-group, server, database
    
    4. sql_server_firewall-rule_list - List firewall rules
       Parameters: resource-group, server
    
    Example usage in agent:
    
    ```python
    from agent_framework import MCPStreamableHTTPTool
    
    async with MCPStreamableHTTPTool(
        name="Azure SQL",
        url="https://your-mcp-server/api/mcp",
    ) as mcp:
        # The agent can now use sql_db_list, sql_server_list, etc.
        pass
    ```
    """
    )


async def main():
    """Run all examples."""
    print("\n" + "=" * 60)
    print("Azure MCP Server Integration Examples")
    print("=" * 60 + "\n")

    await example_with_vscode_mcp()
    print("\n")

    # Only run hosted example if MCP server URL is configured
    if os.getenv("AZURE_MCP_SERVER_URL"):
        await example_with_hosted_mcp()
    else:
        print("⏭️  Skipping hosted MCP example (AZURE_MCP_SERVER_URL not set)")

    print("\n")
    await example_direct_azure_sql_tools()


if __name__ == "__main__":
    asyncio.run(main())
