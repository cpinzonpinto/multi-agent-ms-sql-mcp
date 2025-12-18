#!/usr/bin/env python3
"""
Test MCP Server Connection with DefaultAzureCredential

This script tests the custom MSSQL MCP server's connection
using DefaultAzureCredential (supports Managed Identity).
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()


async def test_direct_connection():
    """Test direct connection using DefaultAzureCredential."""
    print("\n" + "=" * 60)
    print("🔐 Test 1: Direct Connection with DefaultAzureCredential")
    print("=" * 60)

    try:
        import pyodbc
        import struct
        from azure.identity import DefaultAzureCredential

        server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo")
        database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

        # Ensure full server name
        if not server.endswith(".database.windows.net"):
            server = f"{server}.database.windows.net"

        print(f"\n📍 Server: {server}")
        print(f"📍 Database: {database}")

        # Get token using DefaultAzureCredential
        print("\n🔑 Getting token with DefaultAzureCredential...")
        credential = DefaultAzureCredential()
        token = credential.get_token("https://database.windows.net/.default")
        print(f"   ✅ Token acquired (expires: {token.expires_on})")

        # Build connection
        connection_string = (
            f"Driver={{ODBC Driver 18 for SQL Server}};"
            f"Server={server};"
            f"Database={database};"
            f"Encrypt=yes;"
            f"TrustServerCertificate=no;"
        )

        # Encode token for ODBC
        token_bytes = token.token.encode("UTF-16-LE")
        token_struct = struct.pack(
            f"<I{len(token_bytes)}s", len(token_bytes), token_bytes
        )
        SQL_COPT_SS_ACCESS_TOKEN = 1256

        print("\n🔌 Connecting to database...")
        conn = pyodbc.connect(
            connection_string, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct}
        )
        print("   ✅ Connected successfully!")

        # Test query
        print("\n📊 Running test query...")
        cursor = conn.cursor()
        cursor.execute(
            "SELECT DB_NAME() AS [Database], SYSTEM_USER AS [User], @@VERSION AS [Version]"
        )
        row = cursor.fetchone()

        print(f"\n   Database: {row[0]}")
        print(f"   User: {row[1]}")
        print(f"   Version: {row[2][:60]}...")

        # Count tables
        cursor.execute(
            """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_TYPE = 'BASE TABLE'
        """
        )
        table_count = cursor.fetchone()[0]
        print(f"\n   📋 Tables in database: {table_count}")

        conn.close()
        print("\n✅ Direct connection test PASSED!")
        return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def test_mcp_server_connection():
    """Test connection through the MCP server."""
    print("\n" + "=" * 60)
    print("🔧 Test 2: MCP Server Connection")
    print("=" * 60)

    try:
        # Direct import to avoid circular dependency issues in src/__init__.py
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "mssql_mcp_client",
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "src",
                "mcp_client",
                "mssql_mcp_client.py",
            ),
        )
        mcp_client_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mcp_client_module)
        MSSQLMCPClient = mcp_client_module.MSSQLMCPClient

        server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo")
        database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

        print(f"\n📍 Server: {server}")
        print(f"📍 Database: {database}")

        async with MSSQLMCPClient() as client:
            print("\n✅ MCP Server started")

            # List tools
            tools = await client.list_tools()
            print(f"📋 Available tools: {len(tools)}")

            # Connect
            print("\n🔌 Connecting via MCP...")
            result = await client.connect(server, database)

            if result.success:
                print(f"   ✅ {result.data.get('message', 'Connected')}")

                # Get database info
                print("\n📊 Getting database info...")
                info = await client.get_database_info()
                if info.success:
                    data = info.data
                    print(f"   Database: {data.get('database')}")
                    print(f"   Tables: {data.get('table_count')}")
                    print(f"   Views: {data.get('view_count')}")

                # List tables
                print("\n📋 Listing tables...")
                tables = await client.list_tables()
                if tables.success:
                    table_list = tables.data.get("tables", [])
                    for t in table_list[:5]:
                        print(f"   • {t['schema']}.{t['name']}")
                    if len(table_list) > 5:
                        print(f"   ... and {len(table_list) - 5} more")

                # Execute a query
                print("\n🔍 Executing test query...")
                query_result = await client.execute_query(
                    "SELECT TOP 3 * FROM INFORMATION_SCHEMA.TABLES"
                )
                if query_result.success:
                    rows = query_result.data.get("rows", [])
                    print(f"   Returned {len(rows)} rows")

                print("\n✅ MCP Server connection test PASSED!")
                return True
            else:
                print(f"   ❌ Connection failed: {result.error}")
                return False

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def main():
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║   Test MSSQL MCP Server with DefaultAzureCredential          ║")
    print("║   (Supports: Managed Identity, Azure CLI, VS Code, etc.)     ║")
    print("╚══════════════════════════════════════════════════════════════╝")

    # Test 1: Direct connection
    direct_ok = await test_direct_connection()

    if direct_ok:
        # Test 2: MCP server connection
        await test_mcp_server_connection()
    else:
        print("\n⚠️  Skipping MCP test since direct connection failed")

    print("\n" + "=" * 60)
    print("Tests complete!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
