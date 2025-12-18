#!/usr/bin/env python3
"""
Simple Usage Example

This example demonstrates the simplest way to use the Multi-Agent SQL solution
for converting natural language questions to SQL queries.
"""

import asyncio
import os
from dotenv import load_dotenv

# Add parent directory to path
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import MultiAgentSQLOrchestrator, QueryRequest


async def simple_query_example():
    """Simple example of asking a natural language question."""

    # Load environment variables from .env file
    load_dotenv()

    # Create the orchestrator (it will use environment variables for configuration)
    orchestrator = MultiAgentSQLOrchestrator()

    with orchestrator:
        # Ask a simple question
        response = await orchestrator.ask("How many customers do we have?")

        print(f"Question: {response.question}")
        print(f"Generated SQL: {response.generated_query}")
        print(f"Success: {response.success}")

        if response.success:
            print(f"Rows returned: {response.row_count}")
            print(f"Explanation: {response.explanation}")
        else:
            print(f"Error: {response.error}")


async def multiple_questions_example():
    """Example of asking multiple questions."""

    load_dotenv()

    questions = [
        "Show me the top 10 products by sales",
        "What is the average order value?",
        "How many orders were placed this month?",
    ]

    orchestrator = MultiAgentSQLOrchestrator()

    with orchestrator:
        for question in questions:
            print(f"\n{'='*50}")
            print(f"Question: {question}")
            print("=" * 50)

            response = await orchestrator.ask(question)

            if response.success:
                print(f"SQL: {response.generated_query}")
                print(f"Results: {response.row_count} rows")
                if response.explanation:
                    print(f"Summary: {response.explanation[:200]}...")
            else:
                print(f"Error: {response.error}")


async def advanced_query_example():
    """Advanced example with custom configuration."""

    load_dotenv()

    # Create orchestrator with explicit configuration
    orchestrator = MultiAgentSQLOrchestrator(
        connection_string=os.getenv("MSSQL_CONNECTION_STRING"),
        azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
        deployment_name="gpt-4o",
    )

    with orchestrator:
        # Use QueryRequest for more control
        request = QueryRequest(
            question="Find all customers who made purchases over $1000 in the last quarter",
            allow_modifications=False,  # Only SELECT queries
            explain_results=True,  # Include AI explanation
        )

        response = await orchestrator.process_question(request)

        print(f"Generated Query:\n{response.generated_query}\n")

        if response.success and response.data:
            print("Sample Results:")
            for row in response.data[:5]:
                print(f"  {row}")

        if response.explanation:
            print(f"\nInsight:\n{response.explanation}")


async def main():
    """Run examples."""
    print("=" * 60)
    print("Multi-Agent SQL - Usage Examples")
    print("=" * 60)

    print("\n1. Simple Query Example")
    print("-" * 40)
    try:
        await simple_query_example()
    except Exception as e:
        print(f"Error: {e}")

    print("\n2. Multiple Questions Example")
    print("-" * 40)
    try:
        await multiple_questions_example()
    except Exception as e:
        print(f"Error: {e}")

    print("\n3. Advanced Query Example")
    print("-" * 40)
    try:
        await advanced_query_example()
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    asyncio.run(main())
