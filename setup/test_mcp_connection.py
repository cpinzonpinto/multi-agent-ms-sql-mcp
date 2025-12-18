#!/usr/bin/env python3
"""
Azure MCP Server - Connection Test Script

This script tests the connection to your Azure MCP Server
and verifies that SQL tools are available.

Usage:
    python test_mcp_connection.py [server_url]

Examples:
    python test_mcp_connection.py                           # Uses AZURE_MCP_SERVER_URL env var
    python test_mcp_connection.py http://localhost:5000     # Test local server
"""

import asyncio
import os
import sys
from typing import Optional

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def test_http_connection(url: str) -> bool:
    """Test basic HTTP connectivity to the server."""
    import aiohttp

    print(f"\n🔗 Testing HTTP connection to: {url}")

    try:
        async with aiohttp.ClientSession() as session:
            # Test health endpoint
            health_url = f"{url.rstrip('/')}/health"
            async with session.get(health_url, timeout=10) as response:
                if response.status == 200:
                    print(f"   ✅ Health check passed (status: {response.status})")
                    return True
                else:
                    print(f"   ⚠️  Health check returned status: {response.status}")
                    return False
    except aiohttp.ClientError as e:
        print(f"   ❌ Connection failed: {e}")
        return False
    except Exception as e:
        print(f"   ❌ Unexpected error: {e}")
        return False


async def test_mcp_tools(url: str) -> bool:
    """Test MCP tool listing."""
    try:
        from agent_framework import MCPStreamableHTTPTool

        print(f"\n🔧 Testing MCP tools at: {url}")

        mcp_url = f"{url.rstrip('/')}/mcp" if not url.endswith("/mcp") else url

        async with MCPStreamableHTTPTool(
            name="Azure MCP Test",
            url=mcp_url,
            description="Test connection",
        ) as mcp_tool:
            tools = mcp_tool.functions

            if tools:
                print(f"   ✅ Found {len(tools)} tools")

                # Look for SQL tools
                sql_tools = [t for t in tools if "sql" in t.name.lower()]
                if sql_tools:
                    print(f"   ✅ Found {len(sql_tools)} SQL-related tools:")
                    for tool in sql_tools[:5]:
                        print(f"      - {tool.name}")
                    if len(sql_tools) > 5:
                        print(f"      ... and {len(sql_tools) - 5} more")
                else:
                    print("   ⚠️  No SQL tools found (SQL namespace may not be enabled)")

                return True
            else:
                print("   ⚠️  No tools found")
                return False

    except ImportError:
        print(
            "   ⚠️  agent_framework not installed. Run: pip install agent-framework-azure-ai --pre"
        )
        return False
    except Exception as e:
        print(f"   ❌ MCP connection failed: {e}")
        return False


async def test_azure_authentication() -> bool:
    """Test Azure authentication."""
    print("\n🔐 Testing Azure authentication...")

    try:
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential()
        token = credential.get_token("https://management.azure.com/.default")

        if token:
            print("   ✅ Azure authentication successful")
            return True
    except Exception as e:
        print(f"   ❌ Azure authentication failed: {e}")
        print("   💡 Run 'az login' to authenticate")
        return False

    return False


async def main():
    """Run all connection tests."""
    print("=" * 60)
    print("Azure MCP Server - Connection Test")
    print("=" * 60)

    # Get server URL
    if len(sys.argv) > 1:
        server_url = sys.argv[1]
    else:
        server_url = os.getenv("AZURE_MCP_SERVER_URL", "http://localhost:5000")

    print(f"\n📍 Target server: {server_url}")

    # Run tests
    results = {}

    # Test 1: Azure Authentication
    results["azure_auth"] = await test_azure_authentication()

    # Test 2: HTTP Connection
    results["http"] = await test_http_connection(server_url)

    # Test 3: MCP Tools (only if HTTP works)
    if results["http"]:
        results["mcp_tools"] = await test_mcp_tools(server_url)
    else:
        results["mcp_tools"] = False
        print("\n⏭️  Skipping MCP tools test (HTTP connection failed)")

    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)

    all_passed = True
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {test_name}: {status}")
        if not passed:
            all_passed = False

    print("")

    if all_passed:
        print("🎉 All tests passed! Your MCP server is ready to use.")
        print(f"\n📝 Add this to your .env file:")
        print(f"   AZURE_MCP_SERVER_URL={server_url}")
    else:
        print("⚠️  Some tests failed. Check the issues above.")

        if not results.get("azure_auth"):
            print("\n💡 To fix Azure authentication:")
            print("   az login")

        if not results.get("http"):
            print("\n💡 To start the MCP server locally:")
            print("   cd setup && ./setup_local.sh docker")
            print("   # or")
            print("   npx -y @azure/mcp@latest server start --transport sse")

    return 0 if all_passed else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
