#!/usr/bin/env python3
"""
Multi-Agent SQL Query Assistant - Main Entry Point

This script provides a command-line interface for the Multi-Agent SQL solution
that converts natural language questions to SQL queries and executes them.

Usage:
    python main.py                    # Interactive mode
    python main.py "your question"    # Single question mode
    python main.py --demo             # Run demo with sample questions
"""

import asyncio
import argparse
import os
import sys
from dotenv import load_dotenv

# Add src to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import (
    MultiAgentSQLOrchestrator,
    ConversationalSQLAgent,
    DatabaseConnection,
    QueryRequest,
)


def print_banner():
    """Print application banner."""
    print(
        """
╔══════════════════════════════════════════════════════════════════╗
║        Multi-Agent SQL Query Assistant                           ║
║        Powered by Microsoft Agent Framework + Azure MCP          ║
╚══════════════════════════════════════════════════════════════════╝
    """
    )


def print_response(response):
    """Print a formatted response."""
    print("\n" + "=" * 60)
    print(f"📊 Question: {response.question}")
    print("-" * 60)

    if response.success:
        print(f"✅ Status: Success")
        print(f"📝 Generated SQL:\n{response.generated_query}")
        print("-" * 60)
        print(f"📈 Results: {response.row_count} rows returned")

        if response.data and len(response.data) > 0:
            print("\nSample Data (first 5 rows):")
            for i, row in enumerate(response.data[:5]):
                print(f"  {i+1}. {row}")

        if response.explanation:
            print("\n💡 Explanation:")
            print(response.explanation)
    else:
        print(f"❌ Status: Failed")
        print(f"Error: {response.error}")

    print("=" * 60 + "\n")


async def interactive_mode(orchestrator: MultiAgentSQLOrchestrator):
    """Run in interactive mode."""
    print("Interactive mode. Type 'quit' or 'exit' to stop.\n")

    conversational = ConversationalSQLAgent(orchestrator)

    while True:
        try:
            question = input("🔮 Your question: ").strip()

            if question.lower() in ["quit", "exit", "q"]:
                print("👋 Goodbye!")
                break

            if not question:
                continue

            if question.lower() == "history":
                print("\n📜 Conversation History:")
                for item in conversational.get_history():
                    print(f"  {item['role']}: {item['content'][:100]}...")
                continue

            if question.lower() == "clear":
                conversational.clear_history()
                print("🧹 History cleared!")
                continue

            if question.lower() == "refresh":
                orchestrator.refresh_schema()
                print("🔄 Schema refreshed!")
                continue

            response = await orchestrator.ask(question)
            print_response(response)

        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")


async def single_question_mode(orchestrator: MultiAgentSQLOrchestrator, question: str):
    """Process a single question."""
    response = await orchestrator.ask(question)
    print_response(response)


async def demo_mode(orchestrator: MultiAgentSQLOrchestrator):
    """Run demo with sample questions."""
    print("🎮 Running demo mode with sample questions...\n")

    sample_questions = [
        "How many customers do we have?",
        "Show me the top 5 products by sales",
        "What is the total revenue for last month?",
        "List all orders that are pending",
        "Which customer has made the most purchases?",
    ]

    for question in sample_questions:
        print(f"\n🔍 Demo Question: {question}")
        try:
            response = await orchestrator.ask(question)
            print_response(response)
        except Exception as e:
            print(f"❌ Error processing question: {e}")

        await asyncio.sleep(1)  # Brief pause between questions


async def main():
    """Main entry point."""
    # Load environment variables
    load_dotenv()

    # Parse arguments
    parser = argparse.ArgumentParser(
        description="Multi-Agent SQL Query Assistant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py                          # Start interactive mode
  python main.py "How many users exist?"  # Single question
  python main.py --demo                   # Run demo
  python main.py --explain                # Include explanations
        """,
    )
    parser.add_argument("question", nargs="?", help="Question to ask")
    parser.add_argument("--demo", action="store_true", help="Run demo mode")
    parser.add_argument(
        "--no-explain", action="store_true", help="Skip result explanations"
    )
    parser.add_argument("--connection-string", help="Database connection string")

    args = parser.parse_args()

    print_banner()

    # Check required environment variables
    required_vars = ["AZURE_OPENAI_ENDPOINT"]
    missing_vars = [var for var in required_vars if not os.getenv(var)]

    if missing_vars:
        print(f"⚠️  Warning: Missing environment variables: {', '.join(missing_vars)}")
        print("Please set these in your .env file or environment.\n")

    # Initialize orchestrator
    try:
        orchestrator = MultiAgentSQLOrchestrator(
            connection_string=args.connection_string,
        )

        with orchestrator:
            if args.demo:
                await demo_mode(orchestrator)
            elif args.question:
                await single_question_mode(orchestrator, args.question)
            else:
                await interactive_mode(orchestrator)

    except Exception as e:
        print(f"❌ Failed to initialize: {e}")
        print("\nPlease check your configuration:")
        print("  1. Database connection settings in .env")
        print("  2. Azure OpenAI endpoint and deployment name")
        print("  3. ODBC Driver 18 for SQL Server is installed")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
