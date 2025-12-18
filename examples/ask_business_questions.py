#!/usr/bin/env python3
"""
Business Questions Agent Demo

This script demonstrates how to use the custom MCP server to:
1. Connect to Azure SQL using DefaultAzureCredential (Managed Identity)
2. Discover database schema via MCP tools
3. Ask business questions in natural language
4. Generate SQL queries and get answers

Usage:
    python examples/ask_business_questions.py
"""

import asyncio
import json
import os
import sys
import struct
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Direct imports to avoid circular dependency issues
import importlib.util


def load_mcp_client():
    """Load the MCP client module directly."""
    spec = importlib.util.spec_from_file_location(
        "mssql_mcp_client",
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
            "mcp_client",
            "mssql_mcp_client.py",
        ),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.MSSQLMCPClient, module.MCPToolResult


MSSQLMCPClient, MCPToolResult = load_mcp_client()


@dataclass
class TableInfo:
    """Information about a database table."""

    schema: str
    name: str
    columns: List[Dict] = field(default_factory=list)


@dataclass
class QueryResult:
    """Result from a business question."""

    question: str
    sql_query: str
    answer: str
    data: Any = None
    success: bool = True
    error: Optional[str] = None


class BusinessQueryAgent:
    """
    Agent that answers business questions using the MSSQL MCP Server.

    Flow:
    1. Connect to database via MCP
    2. Discover schema (tables, columns) via MCP
    3. When user asks a question:
       a. Use LLM to generate SQL from question + schema context
       b. Execute SQL via MCP
       c. Use LLM to format answer from results
    """

    def __init__(
        self,
        server: str = None,
        database: str = None,
    ):
        self.server = server or os.getenv("AZURE_SQL_SERVER", "sqlservicdemo")
        self.database = database or os.getenv("AZURE_SQL_DATABASE", "az-sql-demo")

        # MCP Client
        self.mcp_client: Optional[MSSQLMCPClient] = None

        # Azure OpenAI
        self.openai_client = None
        self.openai_deployment = os.getenv(
            "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5-chat"
        )

        # Cached schema
        self._tables: List[TableInfo] = []
        self._schema_context: str = ""

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self):
        """Initialize connections."""
        # Start MCP Client
        self.mcp_client = MSSQLMCPClient()
        await self.mcp_client.start()

        # Connect to database via MCP
        print(f"🔌 Connecting to {self.server}/{self.database}...")
        result = await self.mcp_client.connect(self.server, self.database)

        if not result.success:
            raise RuntimeError(f"Failed to connect: {result.error}")
        print(f"   ✅ Connected using DefaultAzureCredential")

        # Initialize Azure OpenAI
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        if endpoint:
            try:
                from azure.identity import DefaultAzureCredential
                from openai import AzureOpenAI

                credential = DefaultAzureCredential()
                token = credential.get_token(
                    "https://cognitiveservices.azure.com/.default"
                )

                self.openai_client = AzureOpenAI(
                    azure_endpoint=endpoint,
                    api_key=token.token,
                    api_version="2024-02-15-preview",
                )
                print(f"   ✅ Azure OpenAI initialized")
            except Exception as e:
                print(f"   ⚠️  OpenAI not available: {e}")

        # Discover schema
        await self._discover_schema()

    async def stop(self):
        """Clean up."""
        if self.mcp_client:
            await self.mcp_client.stop()

    async def _discover_schema(self):
        """Discover database schema via MCP."""
        print("\n📋 Discovering database schema...")

        # Get tables via MCP
        tables_result = await self.mcp_client.list_tables()
        if not tables_result.success:
            print(f"   ⚠️  Could not list tables: {tables_result.error}")
            return

        tables = tables_result.data.get("tables", [])
        print(f"   Found {len(tables)} tables")

        # Get schema for each table via MCP
        for table in tables[:20]:  # Limit to 20 tables
            table_name = table["name"]
            schema_name = table.get("schema", "dbo")

            # Skip system tables
            if schema_name in ["sys", "INFORMATION_SCHEMA"]:
                continue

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
                print(
                    f"   • {schema_name}.{table_name} ({len(schema_result.data.get('columns', []))} columns)"
                )

        # Build context for LLM
        self._schema_context = self._build_schema_context()

    def _build_schema_context(self) -> str:
        """Build schema context string for LLM."""
        if not self._tables:
            return "No tables discovered."

        lines = ["Database Schema:", ""]

        for table in self._tables:
            lines.append(f"Table: {table.schema}.{table.name}")
            for col in table.columns:
                nullable = "NULL" if col.get("is_nullable") else "NOT NULL"
                lines.append(f"  - {col['name']} ({col['data_type']}) {nullable}")
            lines.append("")

        return "\n".join(lines)

    def get_schema_summary(self) -> str:
        """Get a summary of discovered schema."""
        if not self._tables:
            return "No schema discovered yet."

        summary = f"📊 Database: {self.database}\n"
        summary += f"📋 Tables: {len(self._tables)}\n"

        for table in self._tables:
            summary += f"\n  • {table.schema}.{table.name}\n"
            for col in table.columns[:5]:
                summary += f"    - {col['name']} ({col['data_type']})\n"
            if len(table.columns) > 5:
                summary += f"    ... and {len(table.columns) - 5} more columns\n"

        return summary

    async def ask(self, question: str) -> QueryResult:
        """
        Answer a business question.

        Args:
            question: Natural language business question

        Returns:
            QueryResult with SQL, answer, and data
        """
        if not self.openai_client:
            return await self._ask_without_llm(question)

        try:
            # Step 1: Generate SQL from question
            sql_query = await self._generate_sql(question)

            if not sql_query:
                return QueryResult(
                    question=question,
                    sql_query="",
                    answer="I couldn't understand how to query that.",
                    success=False,
                    error="Failed to generate SQL",
                )

            # Step 2: Execute query via MCP
            result = await self.mcp_client.execute_query(sql_query)

            if not result.success:
                return QueryResult(
                    question=question,
                    sql_query=sql_query,
                    answer=f"Query failed: {result.error}",
                    success=False,
                    error=result.error,
                )

            data = result.data.get("rows", [])

            # Step 3: Format answer from results
            answer = await self._format_answer(question, sql_query, data)

            return QueryResult(
                question=question,
                sql_query=sql_query,
                answer=answer,
                data=data,
                success=True,
            )

        except Exception as e:
            return QueryResult(
                question=question,
                sql_query="",
                answer=f"Error: {str(e)}",
                success=False,
                error=str(e),
            )

    async def _ask_without_llm(self, question: str) -> QueryResult:
        """Handle question without LLM (basic pattern matching)."""
        question_lower = question.lower()

        # Simple pattern matching for common questions
        if "how many" in question_lower and "table" in question_lower:
            result = await self.mcp_client.execute_query(
                "SELECT COUNT(*) as count FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE'"
            )
            if result.success:
                count = result.data.get("rows", [{}])[0].get("count", 0)
                return QueryResult(
                    question=question,
                    sql_query="SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES",
                    answer=f"There are {count} tables in the database.",
                    data=result.data.get("rows"),
                    success=True,
                )

        # For other questions, show available tables
        return QueryResult(
            question=question,
            sql_query="",
            answer=f"Without Azure OpenAI, I can only answer basic questions.\n\nAvailable tables:\n{self.get_schema_summary()}",
            success=True,
        )

    async def _generate_sql(self, question: str) -> Optional[str]:
        """Use LLM to generate SQL from natural language."""
        prompt = f"""You are a SQL expert. Given the database schema below, write a SELECT query to answer the user's question.

{self._schema_context}

Rules:
- Write ONLY the SQL query, no explanation
- Use only SELECT statements
- Use proper table aliases
- Handle NULL values appropriately
- Limit results to 100 rows unless specified otherwise

Question: {question}

SQL Query:"""

        try:
            response = self.openai_client.chat.completions.create(
                model=self.openai_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a SQL query generator. Output only valid SQL.",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=500,
                temperature=0,
            )

            sql = response.choices[0].message.content.strip()

            # Clean up SQL (remove markdown code blocks if present)
            if sql.startswith("```"):
                sql = sql.split("\n", 1)[1] if "\n" in sql else sql[3:]
            if sql.endswith("```"):
                sql = sql[:-3]
            sql = sql.strip()

            return sql

        except Exception as e:
            print(f"Error generating SQL: {e}")
            return None

    async def _format_answer(self, question: str, sql: str, data: List[Dict]) -> str:
        """Use LLM to format the answer from query results."""
        if not data:
            return "No results found."

        # Truncate data for the prompt
        sample_data = data[:10]

        prompt = f"""Given this question and SQL query results, provide a clear, concise answer.

Question: {question}

Query Results (showing up to 10 of {len(data)} rows):
{json.dumps(sample_data, indent=2, default=str)}

Provide a natural language answer based on the data:"""

        try:
            response = self.openai_client.chat.completions.create(
                model=self.openai_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "You summarize SQL query results into clear answers.",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=300,
                temperature=0,
            )

            return response.choices[0].message.content.strip()

        except Exception as e:
            # Fallback to raw data
            if len(data) == 1 and len(data[0]) == 1:
                # Single value result
                value = list(data[0].values())[0]
                return f"The answer is: {value}"
            return f"Found {len(data)} results:\n{json.dumps(sample_data, indent=2, default=str)}"

    async def execute_raw_query(self, sql: str) -> MCPToolResult:
        """Execute a raw SQL query via MCP."""
        return await self.mcp_client.execute_query(sql)

    async def get_sample_data(
        self, table_name: str, schema: str = "dbo", limit: int = 5
    ) -> MCPToolResult:
        """Get sample data from a table via MCP."""
        return await self.mcp_client.get_sample_data(table_name, schema, limit)


async def interactive_demo():
    """Run an interactive Q&A session."""
    print("╔══════════════════════════════════════════════════════════════════════╗")
    print("║         Business Query Agent - Ask Questions in Natural Language     ║")
    print("║         (Using Custom MCP Server with DefaultAzureCredential)        ║")
    print("╚══════════════════════════════════════════════════════════════════════╝")

    try:
        async with BusinessQueryAgent() as agent:
            print("\n" + "=" * 70)
            print(agent.get_schema_summary())
            print("=" * 70)

            print("\n💡 Example questions you can ask:")
            print("   • How many products are there?")
            print("   • Show me all the data in the product table")
            print("   • What are the column names in the product table?")
            print("\n📝 Commands:")
            print("   • 'schema' - Show database schema")
            print("   • 'sample <table>' - Show sample data")
            print("   • 'sql <query>' - Execute raw SQL")
            print("   • 'quit' - Exit")
            print("\n" + "-" * 70)

            while True:
                try:
                    user_input = input("\n🔹 Your question: ").strip()

                    if not user_input:
                        continue

                    if user_input.lower() in ["quit", "exit", "q"]:
                        break

                    if user_input.lower() == "schema":
                        print(f"\n{agent.get_schema_summary()}")
                        continue

                    if user_input.lower().startswith("sample "):
                        table = user_input[7:].strip()
                        result = await agent.get_sample_data(table)
                        if result.success:
                            print(f"\n📊 Sample data from {table}:")
                            for row in result.data.get("rows", [])[:5]:
                                print(f"   {row}")
                        else:
                            print(f"   ❌ {result.error}")
                        continue

                    if user_input.lower().startswith("sql "):
                        sql = user_input[4:].strip()
                        result = await agent.execute_raw_query(sql)
                        if result.success:
                            rows = result.data.get("rows", [])
                            print(f"\n📊 Query returned {len(rows)} rows:")
                            for row in rows[:10]:
                                print(f"   {row}")
                            if len(rows) > 10:
                                print(f"   ... and {len(rows) - 10} more")
                        else:
                            print(f"   ❌ {result.error}")
                        continue

                    # Process as business question
                    print("\n🤔 Analyzing your question...")
                    result = await agent.ask(user_input)

                    print(f"\n📝 Generated SQL:")
                    print(f"   {result.sql_query}")

                    print(f"\n💡 Answer:")
                    print(f"   {result.answer}")

                    if result.data and len(result.data) > 0 and len(result.data) <= 10:
                        print(f"\n📊 Raw Data:")
                        for row in result.data:
                            print(f"   {row}")
                    elif result.data and len(result.data) > 10:
                        print(
                            f"\n📊 Raw Data ({len(result.data)} rows, showing first 5):"
                        )
                        for row in result.data[:5]:
                            print(f"   {row}")

                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"\n❌ Error: {e}")

            print("\n👋 Goodbye!")

    except Exception as e:
        print(f"\n❌ Failed to start agent: {e}")
        import traceback

        traceback.print_exc()


async def main():
    """Main entry point."""
    await interactive_demo()


if __name__ == "__main__":
    asyncio.run(main())
