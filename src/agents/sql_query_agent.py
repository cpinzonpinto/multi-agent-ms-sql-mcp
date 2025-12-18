"""
SQL Query Agent Module

This module defines the SQL Query Agent that uses the Microsoft Agent Framework
to generate SQL queries from natural language questions.
"""

import asyncio
from typing import Any
from agent_framework import ChatAgent, AIFunction
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import AzureCliCredential, DefaultAzureCredential

from ..tools.database_tools import (
    DatabaseConnection,
    get_database_schema,
    get_table_relationships,
    format_schema_for_llm,
)


SQL_GENERATION_INSTRUCTIONS = """You are an expert SQL query generator for MS SQL Server databases.

Your role is to:
1. Analyze the user's natural language question
2. Use the provided database schema to understand the available tables and columns
3. Generate a valid, optimized MS SQL query that answers the question
4. Return ONLY the SQL query, no explanations

Guidelines for query generation:
- Always use proper table aliases for readability
- Use JOINs appropriately based on the relationships
- Include proper WHERE clauses for filtering
- Use appropriate aggregate functions (COUNT, SUM, AVG, etc.) when needed
- Always qualify column names with table aliases to avoid ambiguity
- Use TOP clause for limiting results when appropriate
- Avoid SELECT * unless specifically requested
- Consider performance - use indexes when possible
- Handle NULL values appropriately with IS NULL or COALESCE

Safety guidelines:
- Never generate queries that modify data (INSERT, UPDATE, DELETE, DROP, TRUNCATE) unless explicitly requested
- Always generate read-only SELECT queries by default
- If the user asks for modifications, confirm before generating

Output format:
Return ONLY the SQL query without any markdown formatting or code blocks.
"""


class SQLQueryAgent:
    """Agent that generates SQL queries from natural language questions."""

    def __init__(
        self,
        db_connection: DatabaseConnection,
        azure_endpoint: str | None = None,
        deployment_name: str | None = None,
    ):
        """
        Initialize the SQL Query Agent.

        Args:
            db_connection: Database connection for schema introspection
            azure_endpoint: Azure OpenAI endpoint URL
            deployment_name: Model deployment name
        """
        self.db_connection = db_connection
        self._schema_context: str | None = None
        self._agent: ChatAgent | None = None

        # Configure Azure OpenAI client
        import os

        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = deployment_name or os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"
        )

    def _load_schema_context(self) -> str:
        """Load and cache database schema for context."""
        if self._schema_context is None:
            schemas = get_database_schema(self.db_connection)
            relationships = get_table_relationships(self.db_connection)
            self._schema_context = format_schema_for_llm(schemas, relationships)
        return self._schema_context

    def _create_agent(self) -> ChatAgent:
        """Create the chat agent with schema context."""
        schema_context = self._load_schema_context()

        full_instructions = f"""{SQL_GENERATION_INSTRUCTIONS}

{schema_context}
"""

        # Create Azure OpenAI chat client
        chat_client = AzureOpenAIChatClient(
            endpoint=self.azure_endpoint,
            deployment_name=self.deployment_name,
            credential=DefaultAzureCredential(),
        )

        return ChatAgent(
            chat_client=chat_client,
            name="SQLQueryGenerator",
            instructions=full_instructions,
        )

    async def generate_query(self, question: str) -> str:
        """
        Generate a SQL query from a natural language question.

        Args:
            question: Natural language question about the data

        Returns:
            Generated SQL query string
        """
        if self._agent is None:
            self._agent = self._create_agent()

        async with self._agent as agent:
            result = await agent.run(question)

            # Clean up the response - remove any markdown code blocks
            query = result.text.strip()
            if query.startswith("```sql"):
                query = query[6:]
            if query.startswith("```"):
                query = query[3:]
            if query.endswith("```"):
                query = query[:-3]

            return query.strip()

    def refresh_schema(self):
        """Refresh the cached database schema."""
        self._schema_context = None
        self._agent = None


class SQLQueryAgentWithMCP:
    """
    SQL Query Agent that uses Azure MCP Server for enhanced capabilities.

    This agent integrates with the Azure MCP Server to leverage its SQL tools
    for database operations while using the agent for query generation.
    """

    def __init__(
        self,
        mcp_server_url: str | None = None,
        azure_endpoint: str | None = None,
        deployment_name: str | None = None,
    ):
        """
        Initialize the SQL Query Agent with MCP integration.

        Args:
            mcp_server_url: URL of the Azure MCP Server (if self-hosted)
            azure_endpoint: Azure OpenAI endpoint URL
            deployment_name: Model deployment name
        """
        import os

        self.mcp_server_url = mcp_server_url or os.getenv("AZURE_MCP_SERVER_URL")
        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = deployment_name or os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"
        )

    async def generate_and_execute_with_mcp(
        self,
        question: str,
        subscription_id: str,
        resource_group: str,
        server_name: str,
        database_name: str,
    ) -> dict[str, Any]:
        """
        Generate and execute a SQL query using Azure MCP Server tools.

        This method uses the MCP server's SQL capabilities to:
        1. Get database schema information
        2. Generate an appropriate query
        3. Execute the query and return results

        Args:
            question: Natural language question
            subscription_id: Azure subscription ID
            resource_group: Resource group name
            server_name: Azure SQL Server name
            database_name: Database name

        Returns:
            Dictionary with query and results
        """
        from agent_framework import MCPStreamableHTTPTool, ChatAgent
        from agent_framework.azure import AzureOpenAIChatClient

        instructions = f"""{SQL_GENERATION_INSTRUCTIONS}

You have access to Azure MCP Server tools for SQL operations.
Use the available tools to:
1. First, get the database schema information
2. Generate an optimized SQL query based on the schema
3. Return the query that answers the user's question

Azure SQL Server: {server_name}
Database: {database_name}
Resource Group: {resource_group}
"""

        # Create MCP tool connection
        async with MCPStreamableHTTPTool(
            name="Azure MCP SQL",
            url=self.mcp_server_url or "https://learn.microsoft.com/api/mcp",
            description="Azure MCP Server for SQL operations",
        ) as mcp_tool:

            # Create chat client
            chat_client = AzureOpenAIChatClient(
                endpoint=self.azure_endpoint,
                deployment_name=self.deployment_name,
                credential=DefaultAzureCredential(),
            )

            async with ChatAgent(
                chat_client=chat_client,
                name="SQLAgentWithMCP",
                instructions=instructions,
                tools=mcp_tool,
            ) as agent:
                result = await agent.run(question)

                return {
                    "question": question,
                    "response": result.text,
                }
