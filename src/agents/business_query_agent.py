#!/usr/bin/env python3
"""
Business Query Agent using Custom MSSQL MCP Server

This agent uses the custom MSSQL MCP Server to:
1. Connect to databases
2. Explore database structure
3. Build SQL queries based on natural language questions
4. Execute queries and return results

The agent uses Azure OpenAI for understanding questions and generating SQL.
This is designed to be consumed by other agents in a multi-agent system.
"""

import asyncio
import json
import os
from typing import Any, Optional, List, Dict
from dataclasses import dataclass, field

from azure.identity import DefaultAzureCredential
from openai import AzureOpenAI

# Import the MCP client
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp_client.mssql_mcp_client import MSSQLMCPClient, MCPToolResult


@dataclass
class QueryResult:
    """Result from a business question query."""

    question: str
    sql_query: str
    answer: str
    data: Any
    success: bool
    error: Optional[str] = None


@dataclass
class TableInfo:
    """Information about a database table."""

    schema: str
    name: str
    columns: List[Dict] = field(default_factory=list)
    row_count: Optional[int] = None


class BusinessQueryAgent:
    """
    Agent that answers business questions by querying SQL databases via MCP.

    This agent:
    1. Connects to a SQL database via the custom MSSQL MCP Server
    2. Discovers the database schema automatically
    3. Uses an LLM to translate natural language to SQL
    4. Executes queries and formats results

    The key difference from direct database access is that all database
    operations go through MCP tools, making it composable with other agents.

    Usage:
        agent = BusinessQueryAgent(
            server="myserver.database.windows.net",
            database="mydb"
        )
        async with agent:
            answer = await agent.ask("How many products are there?")
            print(answer.answer)
    """

    def __init__(
        self,
        server: str,
        database: str,
        authentication: str = "azure_ad",
        username: str = None,
        password: str = None,
        openai_endpoint: str = None,
        openai_deployment: str = None,
        auto_discover_schema: bool = True,
    ):
        """
        Initialize the Business Query Agent.

        Args:
            server: SQL Server hostname (e.g., myserver.database.windows.net)
            database: Database name
            authentication: "azure_ad" for Azure AD or "sql_auth" for username/password
            username: SQL username (required for sql_auth)
            password: SQL password (required for sql_auth)
            openai_endpoint: Azure OpenAI endpoint (or set AZURE_OPENAI_ENDPOINT)
            openai_deployment: Chat model deployment name (or set AZURE_OPENAI_CHAT_DEPLOYMENT_NAME)
            auto_discover_schema: Whether to automatically discover schema on connect
        """
        self.server = server
        self.database = database
        self.authentication = authentication
        self.username = username
        self.password = password
        self.auto_discover_schema = auto_discover_schema

        # OpenAI configuration
        self.openai_endpoint = openai_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.openai_deployment = openai_deployment or os.getenv(
            "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME"
        )

        # Initialize clients (created in start())
        self.mcp_client: Optional[MSSQLMCPClient] = None
        self.openai_client: Optional[AzureOpenAI] = None

        # Schema cache
        self._tables: List[TableInfo] = []
        self._schema_context: str = ""

    async def __aenter__(self):
        """Start the agent and connect to resources."""
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Clean up resources."""
        await self.stop()

    async def start(self):
        """Start the agent and initialize connections."""
        # Start MCP client
        self.mcp_client = MSSQLMCPClient()
        await self.mcp_client.start()

        # Initialize Azure OpenAI client
        if self.openai_endpoint:
            try:
                credential = DefaultAzureCredential()
                token = credential.get_token(
                    "https://cognitiveservices.azure.com/.default"
                )

                self.openai_client = AzureOpenAI(
                    azure_endpoint=self.openai_endpoint,
                    api_key=token.token,
                    api_version="2024-02-15-preview",
                )
            except Exception as e:
                print(f"Warning: Could not initialize OpenAI client: {e}")

        # Connect to database via MCP
        result = await self.mcp_client.connect(
            server=self.server,
            database=self.database,
            authentication=self.authentication,
            username=self.username,
            password=self.password,
        )

        if not result.success:
            raise RuntimeError(f"Failed to connect to database: {result.error}")

        # Discover schema
        if self.auto_discover_schema:
            await self.discover_schema()

    async def stop(self):
        """Stop the agent and clean up."""
        if self.mcp_client:
            await self.mcp_client.stop()
            self.mcp_client = None

    async def discover_schema(self, max_tables: int = 30):
        """
        Discover and cache the database schema.

        Args:
            max_tables: Maximum number of tables to analyze (for large databases)
        """
        self._tables = []

        # Get list of tables
        tables_result = await self.mcp_client.list_tables()
        if not tables_result.success:
            return

        table_list = tables_result.data.get("tables", [])

        # Get schema for each table
        for table in table_list[:max_tables]:
            table_name = table["name"]
            schema_name = table["schema"]

            schema_result = await self.mcp_client.get_table_schema(
                table_name, schema_name
            )

            if schema_result.success:
                self._tables.append(
                    TableInfo(
                        schema=schema_name,
                        name=table_name,
                        columns=schema_result.data.get("columns", []),
                    )
                )

        # Build schema context for LLM
        self._schema_context = self._build_schema_context()

    def _build_schema_context(self) -> str:
        """Build a formatted schema context for the LLM."""
        if not self._tables:
            return "No tables discovered. Use discover_schema() first."

        lines = [f"Database: {self.database}", "Tables and Columns:"]

        for table in self._tables:
            lines.append(f"\n[{table.schema}].[{table.name}]")

            for col in table.columns:
                pk = " (PK)" if col.get("is_primary_key") else ""
                nullable = " NULL" if col.get("nullable") else " NOT NULL"
                data_type = col["data_type"]

                # Add length/precision info
                if col.get("max_length") and col["max_length"] > 0:
                    data_type += f"({col['max_length']})"
                elif col.get("precision") and col.get("scale"):
                    data_type += f"({col['precision']},{col['scale']})"

                lines.append(f"  - {col['name']}: {data_type}{nullable}{pk}")

        return "\n".join(lines)

    async def ask(self, question: str) -> QueryResult:
        """
        Answer a business question by generating and executing SQL.

        This method:
        1. Uses the LLM to generate a SQL query from the question
        2. Executes the query via MCP tools
        3. Formats the results into a natural language answer

        Args:
            question: Natural language question about the data

        Returns:
            QueryResult with the answer, SQL query, and raw data
        """
        if not self.openai_client:
            return QueryResult(
                question=question,
                sql_query="",
                answer="OpenAI client not configured. Please set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_CHAT_DEPLOYMENT_NAME.",
                data=None,
                success=False,
                error="OpenAI not configured",
            )

        if not self._schema_context:
            return QueryResult(
                question=question,
                sql_query="",
                answer="No database schema discovered. Make sure you're connected to a database.",
                data=None,
                success=False,
                error="No schema",
            )

        # Step 1: Generate SQL query
        sql_query = await self._generate_sql(question)

        if not sql_query:
            return QueryResult(
                question=question,
                sql_query="",
                answer="I couldn't generate a SQL query for this question. Please try rephrasing.",
                data=None,
                success=False,
                error="Query generation failed",
            )

        # Step 2: Execute the query via MCP
        result = await self.mcp_client.execute_query(sql_query)

        if not result.success:
            return QueryResult(
                question=question,
                sql_query=sql_query,
                answer=f"Query execution failed: {result.error}",
                data=None,
                success=False,
                error=result.error,
            )

        # Step 3: Format the answer
        rows = result.data.get("rows", [])
        answer = await self._format_answer(question, sql_query, rows)

        return QueryResult(
            question=question,
            sql_query=sql_query,
            answer=answer,
            data=rows,
            success=True,
        )

    async def _generate_sql(self, question: str) -> Optional[str]:
        """Generate SQL query from natural language using LLM."""
        system_prompt = """You are a SQL Server expert. Generate T-SQL queries to answer user questions.

IMPORTANT RULES:
1. Generate ONLY SELECT queries - never INSERT, UPDATE, DELETE, DROP, or TRUNCATE
2. Use proper SQL Server syntax (TOP instead of LIMIT, square brackets for identifiers)
3. Return ONLY the SQL query, no explanations or markdown
4. Use appropriate JOINs based on relationships
5. Add ORDER BY when relevant
6. Use aggregate functions (COUNT, SUM, AVG) appropriately
7. Always qualify column names with table aliases
8. Handle potential NULLs with ISNULL() or COALESCE()"""

        user_prompt = f"""{self._schema_context}

Question: {question}

Generate the SQL query:"""

        try:
            response = self.openai_client.chat.completions.create(
                model=self.openai_deployment,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0,
                max_tokens=500,
            )

            sql = response.choices[0].message.content.strip()

            # Clean up response (remove markdown if present)
            if sql.startswith("```"):
                lines = sql.split("\n")
                # Remove first and last lines if they're code block markers
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                sql = "\n".join(lines)

            return sql.strip()

        except Exception as e:
            print(f"Error generating SQL: {e}")
            return None

    async def _format_answer(self, question: str, sql: str, rows: List[Dict]) -> str:
        """Format query results into a natural language answer."""
        row_count = len(rows)

        # Handle simple aggregate results
        if row_count == 1 and len(rows[0]) == 1:
            value = list(rows[0].values())[0]
            return f"The answer is: **{value}**"

        if row_count == 0:
            return "No results found for your query."

        # Use LLM for more complex results
        try:
            preview = json.dumps(rows[:5], indent=2, default=str)

            response = self.openai_client.chat.completions.create(
                model=self.openai_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a helpful assistant that explains data query results clearly and concisely. Be direct and informative.",
                    },
                    {
                        "role": "user",
                        "content": f"""Question: {question}

Query returned {row_count} row(s):
{preview}

Provide a clear, concise answer (1-3 sentences):""",
                    },
                ],
                temperature=0.3,
                max_tokens=200,
            )

            return response.choices[0].message.content.strip()

        except Exception:
            # Fallback formatting
            if row_count == 1:
                return f"Result: {rows[0]}"
            else:
                return f"Found {row_count} results. First: {rows[0]}"

    # Additional utility methods

    async def list_tables(self) -> List[str]:
        """Get list of all table names."""
        return [f"{t.schema}.{t.name}" for t in self._tables]

    async def describe_table(self, table_name: str, schema: str = "dbo") -> Dict:
        """Get detailed information about a specific table."""
        result = await self.mcp_client.get_table_schema(table_name, schema)
        return result.data if result.success else {"error": result.error}

    async def sample_data(
        self, table_name: str, schema: str = "dbo", limit: int = 5
    ) -> List[Dict]:
        """Get sample rows from a table."""
        result = await self.mcp_client.get_sample_data(table_name, schema, limit)
        if result.success:
            return result.data.get("rows", [])
        return []

    async def run_query(self, sql: str) -> MCPToolResult:
        """Execute a raw SQL query (must be SELECT)."""
        return await self.mcp_client.execute_query(sql)

    def get_schema_summary(self) -> str:
        """Get a summary of discovered tables."""
        if not self._tables:
            return "No tables discovered."

        return f"Database: {self.database}\nTables: {len(self._tables)}\n" + "\n".join(
            [
                f"  - {t.schema}.{t.name} ({len(t.columns)} columns)"
                for t in self._tables
            ]
        )


# Demo and CLI
async def main():
    """Demo the Business Query Agent."""
    from dotenv import load_dotenv

    load_dotenv()

    print("=" * 70)
    print("🤖 Business Query Agent (MCP-based)")
    print("=" * 70)

    # Configuration from environment
    server = os.getenv("AZURE_SQL_SERVER", "sqlservicdemo.database.windows.net")
    database = os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

    print(f"\n📍 Configuration:")
    print(f"   Server: {server}")
    print(f"   Database: {database}")
    print(f"   OpenAI: {os.getenv('AZURE_OPENAI_ENDPOINT', 'Not set')[:50]}...")

    try:
        async with BusinessQueryAgent(server=server, database=database) as agent:
            print("\n✅ Connected to database via MCP")
            print(f"\n{agent.get_schema_summary()}")

            # Interactive loop
            print("\n" + "-" * 70)
            print("💬 Ask business questions about your data")
            print("   Commands: 'tables', 'describe <table>', 'sample <table>', 'quit'")
            print("-" * 70)

            while True:
                try:
                    user_input = input("\nYou: ").strip()

                    if not user_input:
                        continue

                    if user_input.lower() in ["quit", "exit", "q"]:
                        break

                    if user_input.lower() == "tables":
                        tables = await agent.list_tables()
                        print(f"\nTables ({len(tables)}):")
                        for t in tables:
                            print(f"  - {t}")
                        continue

                    if user_input.lower().startswith("describe "):
                        table = user_input[9:].strip()
                        parts = table.split(".")
                        if len(parts) == 2:
                            info = await agent.describe_table(parts[1], parts[0])
                        else:
                            info = await agent.describe_table(table)
                        print(f"\n{json.dumps(info, indent=2, default=str)}")
                        continue

                    if user_input.lower().startswith("sample "):
                        table = user_input[7:].strip()
                        parts = table.split(".")
                        if len(parts) == 2:
                            rows = await agent.sample_data(parts[1], parts[0])
                        else:
                            rows = await agent.sample_data(table)
                        print(f"\nSample data ({len(rows)} rows):")
                        for row in rows:
                            print(f"  {row}")
                        continue

                    # Regular question
                    print("🔄 Processing...")
                    result = await agent.ask(user_input)

                    print(f"\n📝 SQL:\n   {result.sql_query}")
                    print(f"\n💡 Answer:\n   {result.answer}")

                    if result.data and len(result.data) > 0:
                        print(f"\n📊 Raw data ({len(result.data)} rows):")
                        for row in result.data[:3]:
                            print(f"   {row}")
                        if len(result.data) > 3:
                            print(f"   ... and {len(result.data) - 3} more rows")

                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"Error: {e}")

            print("\n👋 Goodbye!")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()

        print("\n💡 Troubleshooting:")
        print("   1. Install pyodbc: pip install pyodbc")
        print("   2. Install ODBC Driver 18 for SQL Server")
        print("   3. Login to Azure: az login")
        print("   4. Set environment variables in .env:")
        print("      - AZURE_OPENAI_ENDPOINT")
        print("      - AZURE_OPENAI_CHAT_DEPLOYMENT_NAME")


if __name__ == "__main__":
    asyncio.run(main())
