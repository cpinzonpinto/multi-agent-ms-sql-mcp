"""
Multi-Agent SQL Orchestrator Module

This module implements a multi-agent workflow that coordinates:
1. SQL Query Generator Agent - Converts natural language to SQL
2. Query Executor Agent - Safely executes queries and returns results
3. Optional: MCP integration for Azure SQL operations
"""

import asyncio
from typing import Any, Literal
from pydantic import BaseModel
from agent_framework import ChatAgent, AgentThread
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import DefaultAzureCredential

from .sql_query_agent import SQLQueryAgent, SQLQueryAgentWithMCP
from .query_executor_agent import QueryExecutorAgent
from ..tools.database_tools import DatabaseConnection


class QueryRequest(BaseModel):
    """Request model for natural language queries."""

    question: str
    allow_modifications: bool = False
    explain_results: bool = True


class QueryResponse(BaseModel):
    """Response model for query results."""

    question: str
    generated_query: str
    success: bool
    data: list[dict[str, Any]] | None = None
    columns: list[str] | None = None
    row_count: int = 0
    explanation: str | None = None
    error: str | None = None


class MultiAgentSQLOrchestrator:
    """
    Orchestrates multiple agents for natural language to SQL workflow.

    This orchestrator coordinates:
    1. Query Generation: Converting natural language to SQL
    2. Query Validation: Ensuring query safety
    3. Query Execution: Running the query
    4. Result Explanation: Providing insights on the data
    """

    def __init__(
        self,
        db_connection: DatabaseConnection | None = None,
        connection_string: str | None = None,
        azure_endpoint: str | None = None,
        deployment_name: str | None = None,
        use_mcp: bool = False,
        mcp_server_url: str | None = None,
    ):
        """
        Initialize the Multi-Agent SQL Orchestrator.

        Args:
            db_connection: Pre-configured database connection
            connection_string: Connection string (if db_connection not provided)
            azure_endpoint: Azure OpenAI endpoint URL
            deployment_name: Model deployment name
            use_mcp: Whether to use Azure MCP Server integration
            mcp_server_url: URL for self-hosted Azure MCP Server
        """
        import os

        # Database connection
        if db_connection:
            self.db_connection = db_connection
        elif connection_string:
            self.db_connection = DatabaseConnection(connection_string)
        else:
            self.db_connection = DatabaseConnection()

        # Azure OpenAI configuration
        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = deployment_name or os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"
        )

        # MCP configuration
        self.use_mcp = use_mcp
        self.mcp_server_url = mcp_server_url or os.getenv("AZURE_MCP_SERVER_URL")

        # Initialize agents
        self._query_agent: SQLQueryAgent | None = None
        self._executor_agent: QueryExecutorAgent | None = None

    @property
    def query_agent(self) -> SQLQueryAgent:
        """Get or create the SQL Query Agent."""
        if self._query_agent is None:
            self._query_agent = SQLQueryAgent(
                db_connection=self.db_connection,
                azure_endpoint=self.azure_endpoint,
                deployment_name=self.deployment_name,
            )
        return self._query_agent

    @property
    def executor_agent(self) -> QueryExecutorAgent:
        """Get or create the Query Executor Agent."""
        if self._executor_agent is None:
            self._executor_agent = QueryExecutorAgent(
                db_connection=self.db_connection,
                azure_endpoint=self.azure_endpoint,
                deployment_name=self.deployment_name,
            )
        return self._executor_agent

    async def process_question(self, request: QueryRequest) -> QueryResponse:
        """
        Process a natural language question through the multi-agent pipeline.

        Args:
            request: QueryRequest with the question and options

        Returns:
            QueryResponse with results and optional explanation
        """
        try:
            # Step 1: Generate SQL query from natural language
            print(f"🔍 Processing question: {request.question}")
            generated_query = await self.query_agent.generate_query(request.question)
            print(f"📝 Generated SQL:\n{generated_query}")

            # Step 2: Execute and optionally explain
            if request.explain_results:
                result = await self.executor_agent.execute_and_explain(
                    query=generated_query, original_question=request.question
                )
            else:
                exec_result = self.executor_agent.execute(generated_query)
                result = {
                    "query": generated_query,
                    "success": exec_result.success,
                    "data": exec_result.data,
                    "columns": exec_result.columns,
                    "row_count": exec_result.row_count,
                    "error": exec_result.error,
                    "explanation": None,
                }

            return QueryResponse(
                question=request.question,
                generated_query=generated_query,
                success=result.get("success", False),
                data=result.get("data"),
                columns=result.get("columns"),
                row_count=result.get("row_count", 0),
                explanation=result.get("explanation"),
                error=result.get("error"),
            )

        except Exception as e:
            return QueryResponse(
                question=request.question,
                generated_query="",
                success=False,
                error=str(e),
            )

    async def ask(self, question: str, explain: bool = True) -> QueryResponse:
        """
        Convenience method to ask a question.

        Args:
            question: Natural language question
            explain: Whether to explain results

        Returns:
            QueryResponse with results
        """
        request = QueryRequest(question=question, explain_results=explain)
        return await self.process_question(request)

    def refresh_schema(self):
        """Refresh the database schema cache."""
        if self._query_agent:
            self._query_agent.refresh_schema()

    def close(self):
        """Close database connections."""
        self.db_connection.close()

    def __enter__(self):
        self.db_connection.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


class ConversationalSQLAgent:
    """
    A conversational agent that maintains context across multiple questions.

    This agent can handle follow-up questions and maintains conversation history.
    """

    def __init__(
        self,
        orchestrator: MultiAgentSQLOrchestrator,
    ):
        """
        Initialize the Conversational SQL Agent.

        Args:
            orchestrator: MultiAgentSQLOrchestrator instance
        """
        self.orchestrator = orchestrator
        self.conversation_history: list[dict[str, Any]] = []

    async def chat(self, message: str) -> str:
        """
        Send a message and get a response.

        Args:
            message: User message

        Returns:
            Agent response string
        """
        # Check if this looks like a data question
        data_keywords = [
            "show",
            "list",
            "find",
            "get",
            "count",
            "sum",
            "average",
            "total",
            "how many",
            "what",
            "which",
            "where",
            "when",
        ]

        is_data_question = any(keyword in message.lower() for keyword in data_keywords)

        if is_data_question:
            # Process as a SQL question
            response = await self.orchestrator.ask(message)

            # Store in conversation history
            self.conversation_history.append(
                {
                    "role": "user",
                    "content": message,
                    "query": response.generated_query if response.success else None,
                }
            )

            if response.success:
                result_text = (
                    response.explanation or f"Query returned {response.row_count} rows."
                )
                self.conversation_history.append(
                    {"role": "assistant", "content": result_text}
                )
                return result_text
            else:
                error_text = f"I encountered an error: {response.error}"
                self.conversation_history.append(
                    {"role": "assistant", "content": error_text}
                )
                return error_text
        else:
            # Handle as general conversation
            return "I'm a SQL assistant. Please ask me questions about your data!"

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []

    def get_history(self) -> list[dict[str, Any]]:
        """Get conversation history."""
        return self.conversation_history
