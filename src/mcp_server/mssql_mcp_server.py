#!/usr/bin/env python3
"""
Custom MCP Server for MS SQL Database Queries

This MCP server provides tools that an agent can use to:
1. Connect to Azure SQL databases
2. List schemas and tables
3. Get table schemas/structures
4. Execute SELECT queries
5. Build and run business queries

This fills the gap where Azure MCP Server doesn't provide query tools for MS SQL.

Authentication:
- Uses DefaultAzureCredential from azure-identity which supports:
  - Managed Identity (when running in Azure)
  - Azure CLI credentials (for local development)
  - Environment variables
  - Visual Studio Code credentials
"""

import asyncio
import json
import sys
import os
import struct
from typing import Any, Optional
from dataclasses import dataclass, asdict
from enum import Enum

# Azure Identity for DefaultAzureCredential (Managed Identity support)
try:
    from azure.identity import DefaultAzureCredential

    AZURE_IDENTITY_AVAILABLE = True
except ImportError:
    AZURE_IDENTITY_AVAILABLE = False

# MCP Protocol Constants
JSONRPC_VERSION = "2.0"
MCP_PROTOCOL_VERSION = "2024-11-05"


@dataclass
class MCPError:
    """MCP Error response."""

    code: int
    message: str
    data: Optional[Any] = None


class MCPErrorCodes(Enum):
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603


class MSSQLMCPServer:
    """
    MCP Server that provides MS SQL query capabilities.

    This server exposes tools that allow agents to:
    - Connect to SQL databases
    - Explore database structure (schemas, tables, columns)
    - Execute read-only queries
    - Get sample data from tables
    """

    def __init__(self):
        self.connection = None
        self.connection_string = None
        self.server_info = {
            "name": "mssql-query-mcp",
            "version": "1.0.0",
            "description": "MCP Server for MS SQL database queries",
        }

        # Define available tools
        self.tools = [
            {
                "name": "mssql_connect",
                "description": "Connect to an Azure SQL or MS SQL database. Required before any query operations.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "server": {
                            "type": "string",
                            "description": "SQL Server hostname (e.g., myserver.database.windows.net)",
                        },
                        "database": {
                            "type": "string",
                            "description": "Database name to connect to",
                        },
                        "authentication": {
                            "type": "string",
                            "enum": ["azure_ad", "sql_auth"],
                            "description": "Authentication method: 'azure_ad' for Azure AD/Entra, 'sql_auth' for SQL username/password",
                            "default": "azure_ad",
                        },
                        "username": {
                            "type": "string",
                            "description": "SQL username (only for sql_auth)",
                        },
                        "password": {
                            "type": "string",
                            "description": "SQL password (only for sql_auth)",
                        },
                    },
                    "required": ["server", "database"],
                },
            },
            {
                "name": "mssql_list_schemas",
                "description": "List all schemas in the connected database.",
                "inputSchema": {"type": "object", "properties": {}, "required": []},
            },
            {
                "name": "mssql_list_tables",
                "description": "List all tables in the database, optionally filtered by schema.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "schema": {
                            "type": "string",
                            "description": "Schema name to filter tables (optional, defaults to all schemas)",
                        }
                    },
                    "required": [],
                },
            },
            {
                "name": "mssql_get_table_schema",
                "description": "Get the column definitions and structure of a specific table. Use this to understand table structure before writing queries.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "table_name": {
                            "type": "string",
                            "description": "Name of the table",
                        },
                        "schema": {
                            "type": "string",
                            "description": "Schema name (defaults to 'dbo')",
                            "default": "dbo",
                        },
                    },
                    "required": ["table_name"],
                },
            },
            {
                "name": "mssql_get_sample_data",
                "description": "Get sample rows from a table to understand the data format and content.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "table_name": {
                            "type": "string",
                            "description": "Name of the table",
                        },
                        "schema": {
                            "type": "string",
                            "description": "Schema name (defaults to 'dbo')",
                            "default": "dbo",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of rows to return (default: 5, max: 100)",
                            "default": 5,
                        },
                    },
                    "required": ["table_name"],
                },
            },
            {
                "name": "mssql_execute_query",
                "description": "Execute a SELECT query on the database. Only SELECT statements are allowed for safety. Use this to answer business questions after understanding the schema.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The SELECT SQL query to execute. Must start with SELECT.",
                        },
                        "max_rows": {
                            "type": "integer",
                            "description": "Maximum number of rows to return (default: 100, max: 1000)",
                            "default": 100,
                        },
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "mssql_get_database_info",
                "description": "Get information about the connected database including size, tables count, and metadata.",
                "inputSchema": {"type": "object", "properties": {}, "required": []},
            },
            {
                "name": "mssql_disconnect",
                "description": "Disconnect from the current database.",
                "inputSchema": {"type": "object", "properties": {}, "required": []},
            },
        ]

    async def handle_request(self, request: dict) -> dict:
        """Handle incoming MCP JSON-RPC requests."""
        request_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params", {})

        try:
            if method == "initialize":
                return self._create_response(
                    request_id,
                    {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": self.server_info,
                    },
                )

            elif method == "initialized":
                # Notification, no response needed
                return None

            elif method == "tools/list":
                return self._create_response(request_id, {"tools": self.tools})

            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments", {})
                result = await self._call_tool(tool_name, tool_args)
                return self._create_response(
                    request_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(result, indent=2, default=str),
                            }
                        ],
                        "isError": result.get("success") == False,
                    },
                )

            elif method == "ping":
                return self._create_response(request_id, {})

            else:
                return self._create_error_response(
                    request_id,
                    MCPErrorCodes.METHOD_NOT_FOUND.value,
                    f"Method not found: {method}",
                )

        except Exception as e:
            return self._create_error_response(
                request_id, MCPErrorCodes.INTERNAL_ERROR.value, str(e)
            )

    async def _call_tool(self, name: str, arguments: dict) -> dict:
        """Execute a tool and return the result."""
        try:
            if name == "mssql_connect":
                return await self._tool_connect(arguments)
            elif name == "mssql_list_schemas":
                return await self._tool_list_schemas()
            elif name == "mssql_list_tables":
                return await self._tool_list_tables(arguments)
            elif name == "mssql_get_table_schema":
                return await self._tool_get_table_schema(arguments)
            elif name == "mssql_get_sample_data":
                return await self._tool_get_sample_data(arguments)
            elif name == "mssql_execute_query":
                return await self._tool_execute_query(arguments)
            elif name == "mssql_get_database_info":
                return await self._tool_get_database_info()
            elif name == "mssql_disconnect":
                return await self._tool_disconnect()
            else:
                return {"success": False, "error": f"Unknown tool: {name}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_connect(self, args: dict) -> dict:
        """Connect to MS SQL database using DefaultAzureCredential (Managed Identity)."""
        try:
            import pyodbc
        except ImportError:
            return {
                "success": False,
                "error": "pyodbc not installed. Install with: pip install pyodbc",
                "hint": "On macOS, also run: brew install unixodbc",
            }

        server = args.get("server")
        database = args.get("database")
        auth_method = args.get("authentication", "azure_ad")

        if not server or not database:
            return {"success": False, "error": "Server and database are required"}

        # Ensure server has the full domain
        if not server.endswith(".database.windows.net"):
            server = f"{server}.database.windows.net"

        try:
            if auth_method == "azure_ad":
                # Azure AD authentication using DefaultAzureCredential
                # This supports: Managed Identity, Azure CLI, VS Code, Environment Variables
                if not AZURE_IDENTITY_AVAILABLE:
                    return {
                        "success": False,
                        "error": "azure-identity not installed. Install with: pip install azure-identity",
                        "hint": "This is required for DefaultAzureCredential (Managed Identity) authentication",
                    }

                try:
                    # Get token using DefaultAzureCredential
                    # This automatically tries multiple authentication methods:
                    # 1. Environment variables (AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID)
                    # 2. Managed Identity (when running in Azure)
                    # 3. Azure CLI credentials (az login)
                    # 4. Visual Studio Code credentials
                    # 5. Azure PowerShell credentials
                    credential = DefaultAzureCredential()

                    # Get access token for Azure SQL Database
                    token = credential.get_token(
                        "https://database.windows.net/.default"
                    )
                    access_token = token.token

                    # Build connection string
                    connection_string = (
                        f"Driver={{ODBC Driver 18 for SQL Server}};"
                        f"Server={server};"
                        f"Database={database};"
                        f"Encrypt=yes;"
                        f"TrustServerCertificate=no;"
                    )

                    # Create connection with access token
                    # The token needs to be encoded as UTF-16-LE with a length prefix
                    token_bytes = access_token.encode("UTF-16-LE")
                    token_struct = struct.pack(
                        f"<I{len(token_bytes)}s", len(token_bytes), token_bytes
                    )
                    SQL_COPT_SS_ACCESS_TOKEN = 1256

                    # Close existing connection if any
                    if self.connection:
                        try:
                            self.connection.close()
                        except:
                            pass

                    self.connection = pyodbc.connect(
                        connection_string,
                        attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct},
                    )
                    self.connection_string = connection_string

                    return {
                        "success": True,
                        "message": f"Connected to {database} on {server} using DefaultAzureCredential (Managed Identity/Azure AD)",
                        "server": server,
                        "database": database,
                        "authentication": "DefaultAzureCredential",
                    }

                except Exception as e:
                    error_msg = str(e)
                    return {
                        "success": False,
                        "error": f"Failed to authenticate with DefaultAzureCredential: {error_msg}",
                        "hint": "Make sure you have valid credentials. Options: 1) Run 'az login' for local dev, 2) Use Managed Identity in Azure, 3) Set AZURE_CLIENT_ID/SECRET/TENANT_ID env vars",
                    }
            else:
                # SQL authentication
                username = args.get("username")
                password = args.get("password")
                if not username or not password:
                    return {
                        "success": False,
                        "error": "Username and password required for SQL authentication",
                    }

                connection_string = (
                    f"Driver={{ODBC Driver 18 for SQL Server}};"
                    f"Server={server};"
                    f"Database={database};"
                    f"UID={username};"
                    f"PWD={password};"
                    f"Encrypt=yes;"
                    f"TrustServerCertificate=no;"
                )

                # Close existing connection if any
                if self.connection:
                    self.connection.close()

                self.connection = pyodbc.connect(connection_string)
                self.connection_string = connection_string

                return {
                    "success": True,
                    "message": f"Connected to {database} on {server}",
                    "server": server,
                    "database": database,
                }

        except Exception as e:
            return {"success": False, "error": f"Connection failed: {str(e)}"}

    async def _tool_list_schemas(self) -> dict:
        """List all schemas in the database."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        try:
            cursor = self.connection.cursor()
            cursor.execute(
                """
                SELECT SCHEMA_NAME 
                FROM INFORMATION_SCHEMA.SCHEMATA 
                ORDER BY SCHEMA_NAME
            """
            )
            schemas = [row[0] for row in cursor.fetchall()]
            cursor.close()

            return {"success": True, "schemas": schemas, "count": len(schemas)}

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_list_tables(self, args: dict) -> dict:
        """List tables in the database."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        schema_filter = args.get("schema")

        try:
            cursor = self.connection.cursor()

            if schema_filter:
                cursor.execute(
                    """
                    SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
                    FROM INFORMATION_SCHEMA.TABLES 
                    WHERE TABLE_SCHEMA = ?
                    ORDER BY TABLE_SCHEMA, TABLE_NAME
                """,
                    (schema_filter,),
                )
            else:
                cursor.execute(
                    """
                    SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
                    FROM INFORMATION_SCHEMA.TABLES 
                    ORDER BY TABLE_SCHEMA, TABLE_NAME
                """
                )

            tables = [
                {"schema": row[0], "name": row[1], "type": row[2]}
                for row in cursor.fetchall()
            ]
            cursor.close()

            return {"success": True, "tables": tables, "count": len(tables)}

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_get_table_schema(self, args: dict) -> dict:
        """Get the schema/structure of a table."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        table_name = args.get("table_name")
        schema = args.get("schema", "dbo")

        if not table_name:
            return {"success": False, "error": "table_name is required"}

        try:
            cursor = self.connection.cursor()

            # Get column information
            cursor.execute(
                """
                SELECT 
                    c.COLUMN_NAME,
                    c.DATA_TYPE,
                    c.CHARACTER_MAXIMUM_LENGTH,
                    c.NUMERIC_PRECISION,
                    c.NUMERIC_SCALE,
                    c.IS_NULLABLE,
                    c.COLUMN_DEFAULT,
                    CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 'YES' ELSE 'NO' END as IS_PRIMARY_KEY
                FROM INFORMATION_SCHEMA.COLUMNS c
                LEFT JOIN (
                    SELECT ku.COLUMN_NAME, ku.TABLE_NAME, ku.TABLE_SCHEMA
                    FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
                    JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE ku
                        ON tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
                    WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
                ) pk ON c.COLUMN_NAME = pk.COLUMN_NAME 
                    AND c.TABLE_NAME = pk.TABLE_NAME 
                    AND c.TABLE_SCHEMA = pk.TABLE_SCHEMA
                WHERE c.TABLE_NAME = ? AND c.TABLE_SCHEMA = ?
                ORDER BY c.ORDINAL_POSITION
            """,
                (table_name, schema),
            )

            columns = []
            for row in cursor.fetchall():
                col = {
                    "name": row[0],
                    "data_type": row[1],
                    "max_length": row[2],
                    "precision": row[3],
                    "scale": row[4],
                    "nullable": row[5] == "YES",
                    "default": row[6],
                    "is_primary_key": row[7] == "YES",
                }
                columns.append(col)

            cursor.close()

            if not columns:
                return {
                    "success": False,
                    "error": f"Table '{schema}.{table_name}' not found",
                }

            return {
                "success": True,
                "table": f"{schema}.{table_name}",
                "columns": columns,
                "column_count": len(columns),
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_get_sample_data(self, args: dict) -> dict:
        """Get sample data from a table."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        table_name = args.get("table_name")
        schema = args.get("schema", "dbo")
        limit = min(args.get("limit", 5), 100)  # Cap at 100

        if not table_name:
            return {"success": False, "error": "table_name is required"}

        try:
            cursor = self.connection.cursor()

            # Use parameterized table name (need to validate to prevent SQL injection)
            # Since we can't parameterize table names, validate against INFORMATION_SCHEMA
            cursor.execute(
                """
                SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = ? AND TABLE_SCHEMA = ?
            """,
                (table_name, schema),
            )

            if cursor.fetchone()[0] == 0:
                cursor.close()
                return {
                    "success": False,
                    "error": f"Table '{schema}.{table_name}' not found",
                }

            # Safe to use table name now
            query = f"SELECT TOP {limit} * FROM [{schema}].[{table_name}]"
            cursor.execute(query)

            columns = [desc[0] for desc in cursor.description]
            rows = []
            for row in cursor.fetchall():
                rows.append(dict(zip(columns, row)))

            cursor.close()

            return {
                "success": True,
                "table": f"{schema}.{table_name}",
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_execute_query(self, args: dict) -> dict:
        """Execute a SELECT query."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        query = args.get("query", "").strip()
        max_rows = min(args.get("max_rows", 100), 1000)  # Cap at 1000

        if not query:
            return {"success": False, "error": "query is required"}

        # Security: Only allow SELECT statements
        query_upper = query.upper()
        if not query_upper.startswith("SELECT"):
            return {
                "success": False,
                "error": "Only SELECT queries are allowed for safety. Query must start with SELECT.",
            }

        # Block dangerous keywords
        dangerous = [
            "INSERT",
            "UPDATE",
            "DELETE",
            "DROP",
            "CREATE",
            "ALTER",
            "TRUNCATE",
            "EXEC",
            "EXECUTE",
        ]
        for word in dangerous:
            if word in query_upper:
                return {
                    "success": False,
                    "error": f"Query contains forbidden keyword: {word}. Only SELECT queries are allowed.",
                }

        try:
            cursor = self.connection.cursor()

            # Add TOP clause if not present to limit results
            if "TOP" not in query_upper:
                # Insert TOP after SELECT
                query = query[:6] + f" TOP {max_rows} " + query[6:]

            cursor.execute(query)

            columns = [desc[0] for desc in cursor.description]
            rows = []
            for row in cursor.fetchall():
                rows.append(dict(zip(columns, row)))

            cursor.close()

            return {
                "success": True,
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "query": query,
            }

        except Exception as e:
            return {"success": False, "error": str(e), "query": query}

    async def _tool_get_database_info(self) -> dict:
        """Get database information."""
        if not self.connection:
            return {
                "success": False,
                "error": "Not connected. Use mssql_connect first.",
            }

        try:
            cursor = self.connection.cursor()

            # Get database name
            cursor.execute("SELECT DB_NAME()")
            db_name = cursor.fetchone()[0]

            # Get table count
            cursor.execute(
                "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE'"
            )
            table_count = cursor.fetchone()[0]

            # Get view count
            cursor.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.VIEWS")
            view_count = cursor.fetchone()[0]

            # Get schema count
            cursor.execute(
                "SELECT COUNT(DISTINCT TABLE_SCHEMA) FROM INFORMATION_SCHEMA.TABLES"
            )
            schema_count = cursor.fetchone()[0]

            cursor.close()

            return {
                "success": True,
                "database": db_name,
                "table_count": table_count,
                "view_count": view_count,
                "schema_count": schema_count,
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_disconnect(self) -> dict:
        """Disconnect from database."""
        if self.connection:
            try:
                self.connection.close()
                self.connection = None
                self.connection_string = None
                return {"success": True, "message": "Disconnected"}
            except Exception as e:
                return {"success": False, "error": str(e)}
        return {"success": True, "message": "No active connection"}

    def _create_response(self, request_id: Any, result: dict) -> dict:
        """Create a JSON-RPC response."""
        return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "result": result}

    def _create_error_response(self, request_id: Any, code: int, message: str) -> dict:
        """Create a JSON-RPC error response."""
        return {
            "jsonrpc": JSONRPC_VERSION,
            "id": request_id,
            "error": {"code": code, "message": message},
        }

    async def run_stdio(self):
        """Run the MCP server using stdio transport."""
        import sys

        while True:
            try:
                line = sys.stdin.readline()
                if not line:
                    break

                line = line.strip()
                if not line:
                    continue

                request = json.loads(line)
                response = await self.handle_request(request)

                if response:  # Notifications don't get responses
                    sys.stdout.write(json.dumps(response) + "\n")
                    sys.stdout.flush()

            except json.JSONDecodeError as e:
                error_response = self._create_error_response(
                    None, MCPErrorCodes.PARSE_ERROR.value, f"Invalid JSON: {str(e)}"
                )
                sys.stdout.write(json.dumps(error_response) + "\n")
                sys.stdout.flush()
            except Exception as e:
                # Log to stderr to not interfere with protocol
                sys.stderr.write(f"Error: {str(e)}\n")
                sys.stderr.flush()


def main():
    """Entry point for the MCP server."""
    server = MSSQLMCPServer()
    asyncio.run(server.run_stdio())


if __name__ == "__main__":
    main()
