#!/usr/bin/env python3
"""
Azure MCP SQL Agent Demo

This script demonstrates how to use the MCP SQL Agent to interact
with Azure SQL resources through the Model Context Protocol.

Prerequisites:
1. Azure CLI logged in: az login
2. azmcp tool installed: dotnet tool install --global Azure.Mcp
3. Environment variables set (or pass directly):
   - AZURE_SUBSCRIPTION_ID
   - AZURE_RESOURCE_GROUP
   - AZURE_SQL_SERVER (optional)
   - AZURE_OPENAI_ENDPOINT
   - AZURE_OPENAI_DEPLOYMENT_NAME

Usage:
    python examples/mcp_agent_demo.py
"""

import asyncio
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()


async def demo_mcp_client():
    """Demo the raw MCP client."""
    # Import directly to avoid circular imports with database_tools
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "mcp_tools",
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
            "tools",
            "mcp_tools.py",
        ),
    )
    mcp_tools = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_tools)
    AzureMCPClient = mcp_tools.AzureMCPClient

    print("\n" + "=" * 60)
    print("🔧 Demo 1: Raw MCP Client")
    print("=" * 60)

    try:
        async with AzureMCPClient(namespaces=["sql"], mode="all") as client:
            # List available tools
            tools = await client.list_tools()
            print(f"\n✅ Connected to Azure MCP Server")
            print(f"📋 Found {len(tools)} total tools")

            # Filter SQL tools
            sql_tools = [t for t in tools if t.get("name", "").startswith("sql_")]
            print(f"\n🗄️  SQL Tools ({len(sql_tools)}):")
            for tool in sql_tools:
                name = tool.get("name", "")
                desc = tool.get("description", "")[:60]
                print(f"   • {name}")
                print(f"     {desc}...")

            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        print("\n💡 Make sure:")
        print("   1. You're logged in: az login")
        print("   2. azmcp is installed: dotnet tool install --global Azure.Mcp")
        return False


async def demo_mcp_sql_agent():
    """Demo the MCP SQL Agent."""
    # Import directly to avoid circular imports with database_tools
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "mcp_sql_agent",
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
            "agents",
            "mcp_sql_agent.py",
        ),
    )
    mcp_sql_agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_sql_agent)
    MCPSQLAgent = mcp_sql_agent.MCPSQLAgent

    print("\n" + "=" * 60)
    print("🤖 Demo 2: MCP SQL Agent")
    print("=" * 60)

    # Get configuration
    subscription = os.getenv("AZURE_SUBSCRIPTION_ID")
    resource_group = os.getenv("AZURE_RESOURCE_GROUP")

    if not subscription or not resource_group:
        print("\n⚠️  Missing environment variables:")
        if not subscription:
            print("   - AZURE_SUBSCRIPTION_ID")
        if not resource_group:
            print("   - AZURE_RESOURCE_GROUP")
        print("\n📝 Set these in your .env file or environment.")
        return False

    print(f"\n📍 Azure Context:")
    print(f"   Subscription: {subscription}")
    print(f"   Resource Group: {resource_group}")

    try:
        async with MCPSQLAgent(
            subscription_id=subscription,
            resource_group=resource_group,
        ) as agent:

            # List tools
            tools = await agent.list_tools()
            print(f"\n✅ Agent started with {len(tools)} tools")

            # Try to discover resources
            print("\n🔍 Discovering Azure SQL resources...")
            resources = await agent.discover_resources()

            servers = resources.get("servers", [])
            if servers:
                print(f"\n📊 Found {len(servers)} SQL server(s):")
                for server in servers:
                    name = server.get("name", "Unknown")
                    location = server.get("location", "Unknown")
                    state = server.get("state", "Unknown")
                    print(f"   • {name} ({location}) - {state}")

                    # List databases
                    dbs = resources.get("databases", {}).get(name, [])
                    if dbs:
                        print(f"     Databases: {len(dbs)}")
                        for db in dbs[:3]:
                            db_name = db.get("name", "Unknown")
                            print(f"       - {db_name}")
                        if len(dbs) > 3:
                            print(f"       ... and {len(dbs) - 3} more")
            else:
                print("\n📭 No SQL servers found in this resource group")
                print("   This is normal if you don't have any SQL servers deployed.")

            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def demo_interactive():
    """Interactive demo with the MCP SQL Agent."""
    # Import directly to avoid circular imports with database_tools
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "mcp_sql_agent",
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
            "agents",
            "mcp_sql_agent.py",
        ),
    )
    mcp_sql_agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_sql_agent)
    MCPSQLAgent = mcp_sql_agent.MCPSQLAgent

    print("\n" + "=" * 60)
    print("💬 Demo 3: Interactive MCP SQL Agent")
    print("=" * 60)

    subscription = os.getenv("AZURE_SUBSCRIPTION_ID")
    resource_group = os.getenv("AZURE_RESOURCE_GROUP")

    if not subscription or not resource_group:
        print("\n⚠️  Skipping interactive demo - missing Azure context")
        return False

    if not os.getenv("AZURE_OPENAI_ENDPOINT"):
        print("\n⚠️  Skipping interactive demo - missing AZURE_OPENAI_ENDPOINT")
        return False

    print("\n🎯 Ask questions about your Azure SQL resources!")
    print("   Type 'quit' to exit\n")

    try:
        async with MCPSQLAgent(
            subscription_id=subscription,
            resource_group=resource_group,
        ) as agent:

            while True:
                try:
                    question = input("You: ").strip()
                    if question.lower() in ["quit", "exit", "q"]:
                        break
                    if not question:
                        continue

                    print("Agent: Thinking...")
                    answer = await agent.ask(question)
                    print(f"Agent: {answer}\n")

                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"Error: {e}\n")

            print("\n👋 Goodbye!")
            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        return False


async def main():
    """Run all demos."""
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║         Azure MCP SQL Agent - Demo                           ║")
    print("╚══════════════════════════════════════════════════════════════╝")

    # Check prerequisites
    print("\n🔍 Checking prerequisites...")

    # Check azmcp
    import shutil

    if not shutil.which("azmcp"):
        print("\n❌ 'azmcp' command not found!")
        print("   Install with: dotnet tool install --global Azure.Mcp")
        return
    print("   ✅ azmcp installed")

    # Check Azure CLI login
    import subprocess

    result = subprocess.run(
        ["az", "account", "show", "--query", "name", "-o", "tsv"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("\n❌ Not logged in to Azure CLI!")
        print("   Run: az login")
        return
    print(f"   ✅ Azure CLI: {result.stdout.strip()}")

    # Run demos
    success = await demo_mcp_client()

    if success:
        await demo_mcp_sql_agent()

    # Optional: Interactive demo
    print("\n" + "-" * 60)
    response = input("Run interactive demo? (y/N): ").strip().lower()
    if response == "y":
        await demo_interactive()


if __name__ == "__main__":
    asyncio.run(main())
