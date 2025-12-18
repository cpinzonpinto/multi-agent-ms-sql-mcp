#!/usr/bin/env python3
"""
Business Query Agent Demo

This script demonstrates the MCP-based SQL Query Agent that can:
1. Connect to Azure SQL databases
2. Discover database schema automatically
3. Answer business questions using natural language
4. Generate and execute SQL queries via MCP

Prerequisites:
1. Install pyodbc: pip install pyodbc
2. Install ODBC Driver 18 for SQL Server
3. Azure CLI login: az login
4. Set environment variables in .env:
   - AZURE_SQL_SERVER (optional, defaults to sqlservicdemo.database.windows.net)
   - AZURE_SQL_DATABASE (optional, defaults to az-sql-demo)
   - AZURE_OPENAI_ENDPOINT
   - AZURE_OPENAI_CHAT_DEPLOYMENT_NAME

Usage:
    python examples/business_query_demo.py
"""

import asyncio
import os
import sys
import subprocess
import shutil

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()


def check_prerequisites():
    """Check that all prerequisites are met."""
    print("🔍 Checking prerequisites...\n")
    all_good = True

    # Check Python version
    py_version = sys.version_info
    if py_version >= (3, 10):
        print(f"   ✅ Python {py_version.major}.{py_version.minor}")
    else:
        print(f"   ❌ Python {py_version.major}.{py_version.minor} (need 3.10+)")
        all_good = False

    # Check pyodbc
    try:
        import pyodbc

        print(f"   ✅ pyodbc {pyodbc.version}")
    except ImportError:
        print("   ❌ pyodbc not installed")
        print("      Install: pip install pyodbc")
        print("      On macOS: brew install unixodbc && pip install pyodbc")
        all_good = False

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
            print("   ❌ Azure CLI not logged in")
            print("      Run: az login")
            all_good = False
    except FileNotFoundError:
        print("   ❌ Azure CLI not installed")
        all_good = False
    except subprocess.TimeoutExpired:
        print("   ⚠️  Azure CLI check timed out")

    # Check Azure OpenAI config
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    deployment = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME")

    if endpoint:
        print(f"   ✅ AZURE_OPENAI_ENDPOINT: {endpoint[:40]}...")
    else:
        print("   ❌ AZURE_OPENAI_ENDPOINT not set")
        all_good = False

    if deployment:
        print(f"   ✅ AZURE_OPENAI_CHAT_DEPLOYMENT_NAME: {deployment}")
    else:
        print("   ❌ AZURE_OPENAI_CHAT_DEPLOYMENT_NAME not set")
        all_good = False

    # Check SQL config
    server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
    database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")
    print(f"\n   📍 SQL Server: {server}")
    print(f"   📍 Database: {database}")

    return all_good


async def demo_mcp_server():
    """Test the custom MCP server directly."""
    print("\n" + "=" * 70)
    print("🔧 Demo 1: Custom MSSQL MCP Server")
    print("=" * 70)

    # Import the MCP client directly to avoid circular imports
    from src.mcp_client.mssql_mcp_client import MSSQLMCPClient

    try:
        async with MSSQLMCPClient() as client:
            # List available tools
            tools = await client.list_tools()

            print(f"\n✅ MCP Server started successfully")
            print(f"📋 Available tools ({len(tools)}):")

            for tool in tools:
                print(f"\n   • {tool['name']}")
                print(f"     {tool['description'][:70]}...")

            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        return False


async def demo_mcp_connection():
    """Test connecting to the database via MCP."""
    print("\n" + "=" * 70)
    print("🔌 Demo 2: Database Connection via MCP")
    print("=" * 70)

    from src.mcp_client.mssql_mcp_client import MSSQLMCPClient

    server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
    database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

    try:
        async with MSSQLMCPClient() as client:
            # Connect to database
            print(f"\n📍 Connecting to {server}/{database}...")
            result = await client.connect(server, database)

            if result.success:
                print(f"   ✅ Connected!")

                # Get database info
                info = await client.get_database_info()
                if info.success:
                    data = info.data
                    print(f"\n📊 Database Info:")
                    print(f"   Database: {data.get('database')}")
                    print(f"   Tables: {data.get('table_count')}")
                    print(f"   Views: {data.get('view_count')}")

                # List tables
                tables = await client.list_tables()
                if tables.success:
                    table_list = tables.data.get("tables", [])
                    print(f"\n📋 Tables ({len(table_list)}):")
                    for t in table_list[:10]:
                        print(f"   • {t['schema']}.{t['name']}")
                    if len(table_list) > 10:
                        print(f"   ... and {len(table_list) - 10} more")

                return True
            else:
                print(f"   ❌ Connection failed: {result.error}")
                return False

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def demo_business_queries():
    """Demo the full Business Query Agent."""
    print("\n" + "=" * 70)
    print("🤖 Demo 3: Business Query Agent")
    print("=" * 70)

    from src.agents.business_query_agent import BusinessQueryAgent

    server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
    database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

    try:
        print(f"\n📍 Starting Business Query Agent...")
        print(f"   Server: {server}")
        print(f"   Database: {database}")

        async with BusinessQueryAgent(server=server, database=database) as agent:
            print("\n✅ Agent ready!")
            print(f"\n{agent.get_schema_summary()}")

            # Sample questions to try
            sample_questions = [
                "How many tables are in this database?",
                "What is the total count of records?",
                "Show me the schema structure",
            ]

            print("\n💡 Sample questions you can ask:")
            for q in sample_questions:
                print(f"   • {q}")

            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def interactive_demo():
    """Run interactive Q&A session."""
    print("\n" + "=" * 70)
    print("💬 Interactive Business Query Session")
    print("=" * 70)

    # Direct import to avoid package init issues
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from src.agents.business_query_agent import BusinessQueryAgent

    server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
    database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

    try:
        async with BusinessQueryAgent(server=server, database=database) as agent:
            print("\n✅ Ready to answer your business questions!")
            print("\n📋 Commands:")
            print("   • Type a question to query the database")
            print("   • 'tables' - List all tables")
            print("   • 'sample <table>' - View sample data")
            print("   • 'quit' - Exit")
            print("\n" + "-" * 70)

            while True:
                try:
                    user_input = input("\n🔹 You: ").strip()

                    if not user_input:
                        continue

                    if user_input.lower() in ["quit", "exit", "q"]:
                        break

                    if user_input.lower() == "tables":
                        tables = await agent.list_tables()
                        print(f"\n📋 Available tables ({len(tables)}):")
                        for t in tables:
                            print(f"   • {t}")
                        continue

                    if user_input.lower().startswith("sample "):
                        table = user_input[7:].strip()
                        parts = table.split(".")
                        if len(parts) == 2:
                            rows = await agent.sample_data(parts[1], parts[0])
                        else:
                            rows = await agent.sample_data(table)

                        print(f"\n📊 Sample data from {table}:")
                        for row in rows[:5]:
                            print(f"   {row}")
                        continue

                    # Process question
                    print("\n🔄 Processing your question...")
                    result = await agent.ask(user_input)

                    if result.success:
                        print(f"\n📝 Generated SQL:")
                        print(f"   {result.sql_query}")

                        print(f"\n💡 Answer:")
                        print(f"   {result.answer}")

                        if result.data and len(result.data) > 0:
                            print(f"\n📊 Data ({len(result.data)} rows):")
                            for row in result.data[:5]:
                                print(f"   {row}")
                            if len(result.data) > 5:
                                print(f"   ... ({len(result.data) - 5} more rows)")
                    else:
                        print(f"\n❌ Error: {result.error}")

                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"\n❌ Error: {e}")

            print("\n👋 Goodbye!")
            return True

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return False


async def main():
    """Main entry point."""
    print("╔══════════════════════════════════════════════════════════════════════╗")
    print("║           Business Query Agent - MCP Demo                             ║")
    print("║  Answer business questions using natural language → SQL → Results    ║")
    print("╚══════════════════════════════════════════════════════════════════════╝")

    # Check prerequisites
    if not check_prerequisites():
        print("\n" + "=" * 70)
        print("⚠️  Some prerequisites are missing. Please fix them and try again.")
        print("=" * 70)
        return

    print("\n" + "=" * 70)
    print("✅ All prerequisites met!")
    print("=" * 70)

    # Run demos
    success = await demo_mcp_server()

    if success:
        success = await demo_mcp_connection()

    if success:
        success = await demo_business_queries()

    # Ask about interactive demo
    if success:
        print("\n" + "-" * 70)
        response = input("\n🎯 Run interactive demo? (y/N): ").strip().lower()
        if response == "y":
            await interactive_demo()

    print("\n" + "=" * 70)
    print("Demo complete!")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
