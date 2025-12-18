"""
Query Executor Agent Module

This agent is responsible for safely executing SQL queries generated
by the SQL Query Agent and formatting the results.
"""

import asyncio
from typing import Any
from agent_framework import ChatAgent, AIFunction, function_tool
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import DefaultAzureCredential

from ..tools.database_tools import (
    DatabaseConnection,
    QueryResult,
    execute_query,
)


EXECUTOR_INSTRUCTIONS = """You are a SQL query execution specialist.

Your responsibilities:
1. Review SQL queries for safety before execution
2. Execute the queries using the provided tool
3. Format and present the results clearly
4. Handle any errors gracefully

Safety checks before execution:
- Verify the query is read-only (SELECT) unless explicitly allowed
- Check for potential SQL injection patterns
- Validate that the query is syntactically correct

When presenting results:
- Format data in a clear, readable manner
- Summarize large result sets
- Highlight key findings
- Provide insights when relevant
"""


class QueryExecutorAgent:
    """Agent that executes SQL queries and returns formatted results."""

    def __init__(
        self,
        db_connection: DatabaseConnection,
        azure_endpoint: str | None = None,
        deployment_name: str | None = None,
        allow_modifications: bool = False,
    ):
        """
        Initialize the Query Executor Agent.

        Args:
            db_connection: Database connection for query execution
            azure_endpoint: Azure OpenAI endpoint URL
            deployment_name: Model deployment name
            allow_modifications: Whether to allow data modification queries
        """
        self.db_connection = db_connection
        self.allow_modifications = allow_modifications

        import os

        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = deployment_name or os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"
        )

    def _is_safe_query(self, query: str) -> tuple[bool, str]:
        """
        Check if a query is safe to execute.

        Args:
            query: SQL query string

        Returns:
            Tuple of (is_safe, reason)
        """
        query_upper = query.upper().strip()

        # Dangerous keywords that modify data
        dangerous_keywords = [
            "INSERT",
            "UPDATE",
            "DELETE",
            "DROP",
            "TRUNCATE",
            "ALTER",
            "CREATE",
            "EXEC",
            "EXECUTE",
            "GRANT",
            "REVOKE",
        ]

        if not self.allow_modifications:
            for keyword in dangerous_keywords:
                # Check if keyword appears at start of query or after semicolon
                if query_upper.startswith(keyword) or f"; {keyword}" in query_upper:
                    return False, f"Query contains dangerous keyword: {keyword}"

        # Check for common SQL injection patterns
        injection_patterns = ["--", ";--", "/*", "*/", "@@", "CHAR(", "NCHAR("]
        for pattern in injection_patterns:
            if pattern in query:
                return (
                    False,
                    f"Query contains potential SQL injection pattern: {pattern}",
                )

        return True, "Query is safe to execute"

    def execute(self, query: str) -> QueryResult:
        """
        Execute a SQL query with safety checks.

        Args:
            query: SQL query string

        Returns:
            QueryResult with data or error
        """
        # Safety check
        is_safe, reason = self._is_safe_query(query)
        if not is_safe:
            return QueryResult(success=False, error=f"Query rejected: {reason}")

        # Execute the query
        return execute_query(self.db_connection, query)

    async def execute_and_explain(
        self, query: str, original_question: str
    ) -> dict[str, Any]:
        """
        Execute a query and provide an AI-generated explanation of results.

        Args:
            query: SQL query to execute
            original_question: The original natural language question

        Returns:
            Dictionary with query, results, and explanation
        """
        # Execute the query
        result = self.execute(query)

        if not result.success:
            return {
                "query": query,
                "success": False,
                "error": result.error,
                "explanation": f"Query execution failed: {result.error}",
            }

        # Create an agent to explain the results
        chat_client = AzureOpenAIChatClient(
            endpoint=self.azure_endpoint,
            deployment_name=self.deployment_name,
            credential=DefaultAzureCredential(),
        )

        explanation_prompt = f"""Based on the original question and query results, provide a clear explanation.

Original Question: {original_question}

SQL Query Executed:
{query}

Query Results ({result.row_count} rows):
{self._format_results_for_llm(result)}

Please:
1. Directly answer the original question based on the data
2. Highlight key findings
3. Note any interesting patterns or insights
4. Keep the response concise and focused
"""

        async with ChatAgent(
            chat_client=chat_client,
            name="ResultsExplainer",
            instructions="You explain SQL query results in a clear, concise manner.",
        ) as agent:
            explanation_result = await agent.run(explanation_prompt)

            return {
                "query": query,
                "success": True,
                "data": result.data,
                "columns": result.columns,
                "row_count": result.row_count,
                "explanation": explanation_result.text,
            }

    def _format_results_for_llm(self, result: QueryResult, max_rows: int = 50) -> str:
        """Format query results for LLM consumption."""
        if not result.data:
            return "No data returned"

        # Limit rows for LLM context
        data_subset = result.data[:max_rows]
        truncated = len(result.data) > max_rows

        # Format as simple table
        lines = []
        if result.columns:
            lines.append(" | ".join(result.columns))
            lines.append("-" * len(lines[0]))

        for row in data_subset:
            values = [
                str(row.get(col, "NULL")) for col in (result.columns or row.keys())
            ]
            lines.append(" | ".join(values))

        if truncated:
            lines.append(f"... and {len(result.data) - max_rows} more rows")

        return "\n".join(lines)


# Tool function for agent integration
@function_tool
def execute_sql_query(query: str, db_connection: DatabaseConnection) -> dict[str, Any]:
    """
    Execute a SQL query against the database.

    Args:
        query: The SQL query to execute
        db_connection: Database connection instance

    Returns:
        Dictionary with query results or error information
    """
    executor = QueryExecutorAgent(db_connection)
    result = executor.execute(query)

    return {
        "success": result.success,
        "data": result.data,
        "columns": result.columns,
        "row_count": result.row_count,
        "error": result.error,
    }
