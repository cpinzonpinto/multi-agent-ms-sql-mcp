"""
Tools Package Initialization

Note: database_tools requires pyodbc/unixodbc which may not be installed.
MCP tools work independently and don't require database drivers.
"""

# MCP tools (always available)
from .mcp_tools import (
    AzureMCPClient,
    MCPToolResult,
    get_mcp_client,
)

__all__ = [
    # MCP tools
    "AzureMCPClient",
    "MCPToolResult",
    "get_mcp_client",
]

# Database tools (optional - require pyodbc/unixodbc)
try:
    from .database_tools import (
        DatabaseConnection,
        QueryResult,
        TableSchema,
        get_database_schema,
        get_table_relationships,
        execute_query,
        format_schema_for_llm,
    )

    __all__.extend(
        [
            "DatabaseConnection",
            "QueryResult",
            "TableSchema",
            "get_database_schema",
            "get_table_relationships",
            "execute_query",
            "format_schema_for_llm",
        ]
    )
except ImportError as e:
    import warnings

    warnings.warn(
        f"database_tools not available (missing pyodbc/unixodbc): {e}. "
        "Install with: brew install unixodbc && pip install pyodbc"
    )
