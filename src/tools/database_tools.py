"""
Database Tools Module

Provides tools for MS SQL database operations including schema introspection,
query execution, and data retrieval.
"""

import os
import pyodbc
from typing import Any
from pydantic import BaseModel, Field


class QueryResult(BaseModel):
    """Represents the result of a SQL query execution."""

    success: bool
    data: list[dict[str, Any]] | None = None
    columns: list[str] | None = None
    row_count: int = 0
    error: str | None = None


class TableSchema(BaseModel):
    """Represents a database table schema."""

    table_name: str
    columns: list[dict[str, Any]]


class DatabaseConnection:
    """Manages MS SQL database connections and operations."""

    def __init__(self, connection_string: str | None = None):
        """
        Initialize database connection.

        Args:
            connection_string: ODBC connection string. If not provided,
                              will be constructed from environment variables.
        """
        if connection_string:
            self.connection_string = connection_string
        else:
            self.connection_string = self._build_connection_string()
        self._connection: pyodbc.Connection | None = None

    def _build_connection_string(self) -> str:
        """Build connection string from environment variables."""
        # Check for direct connection string first
        conn_str = os.getenv("MSSQL_CONNECTION_STRING")
        if conn_str:
            return conn_str

        # Build from individual components
        server = os.getenv("MSSQL_SERVER")
        database = os.getenv("MSSQL_DATABASE")
        username = os.getenv("MSSQL_USERNAME")
        password = os.getenv("MSSQL_PASSWORD")

        if not all([server, database]):
            raise ValueError(
                "Database configuration missing. Set either MSSQL_CONNECTION_STRING "
                "or MSSQL_SERVER, MSSQL_DATABASE, MSSQL_USERNAME, MSSQL_PASSWORD"
            )

        # Support for Azure AD authentication if no username/password
        if username and password:
            return (
                f"Driver={{ODBC Driver 18 for SQL Server}};"
                f"Server={server};"
                f"Database={database};"
                f"Uid={username};"
                f"Pwd={password};"
                f"Encrypt=yes;"
                f"TrustServerCertificate=no;"
                f"Connection Timeout=30;"
            )
        else:
            # Azure AD Interactive authentication
            return (
                f"Driver={{ODBC Driver 18 for SQL Server}};"
                f"Server={server};"
                f"Database={database};"
                f"Authentication=ActiveDirectoryInteractive;"
                f"Encrypt=yes;"
                f"TrustServerCertificate=no;"
                f"Connection Timeout=30;"
            )

    def connect(self) -> pyodbc.Connection:
        """Establish database connection."""
        if self._connection is None:
            self._connection = pyodbc.connect(self.connection_string)
        return self._connection

    def close(self):
        """Close database connection."""
        if self._connection:
            self._connection.close()
            self._connection = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def get_database_schema(db: DatabaseConnection) -> list[TableSchema]:
    """
    Retrieve the complete database schema including all tables and their columns.

    Args:
        db: Database connection instance

    Returns:
        List of TableSchema objects describing all tables
    """
    conn = db.connect()
    cursor = conn.cursor()

    # Get all tables
    tables_query = """
    SELECT 
        t.TABLE_SCHEMA,
        t.TABLE_NAME,
        t.TABLE_TYPE
    FROM INFORMATION_SCHEMA.TABLES t
    WHERE t.TABLE_TYPE IN ('BASE TABLE', 'VIEW')
    ORDER BY t.TABLE_SCHEMA, t.TABLE_NAME
    """

    cursor.execute(tables_query)
    tables = cursor.fetchall()

    schemas = []
    for schema_name, table_name, table_type in tables:
        full_table_name = f"{schema_name}.{table_name}"

        # Get columns for this table
        columns_query = """
        SELECT 
            c.COLUMN_NAME,
            c.DATA_TYPE,
            c.IS_NULLABLE,
            c.CHARACTER_MAXIMUM_LENGTH,
            c.NUMERIC_PRECISION,
            c.NUMERIC_SCALE,
            c.COLUMN_DEFAULT,
            CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END as IS_PRIMARY_KEY
        FROM INFORMATION_SCHEMA.COLUMNS c
        LEFT JOIN (
            SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE ku
                ON tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
            WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
        ) pk ON c.TABLE_SCHEMA = pk.TABLE_SCHEMA 
            AND c.TABLE_NAME = pk.TABLE_NAME 
            AND c.COLUMN_NAME = pk.COLUMN_NAME
        WHERE c.TABLE_SCHEMA = ? AND c.TABLE_NAME = ?
        ORDER BY c.ORDINAL_POSITION
        """

        cursor.execute(columns_query, (schema_name, table_name))
        columns = []
        for row in cursor.fetchall():
            columns.append(
                {
                    "name": row[0],
                    "data_type": row[1],
                    "is_nullable": row[2] == "YES",
                    "max_length": row[3],
                    "numeric_precision": row[4],
                    "numeric_scale": row[5],
                    "default_value": row[6],
                    "is_primary_key": bool(row[7]),
                }
            )

        schemas.append(TableSchema(table_name=full_table_name, columns=columns))

    return schemas


def get_table_relationships(db: DatabaseConnection) -> list[dict[str, Any]]:
    """
    Retrieve all foreign key relationships in the database.

    Args:
        db: Database connection instance

    Returns:
        List of relationship dictionaries
    """
    conn = db.connect()
    cursor = conn.cursor()

    query = """
    SELECT 
        fk.name AS constraint_name,
        OBJECT_SCHEMA_NAME(fk.parent_object_id) AS from_schema,
        OBJECT_NAME(fk.parent_object_id) AS from_table,
        COL_NAME(fkc.parent_object_id, fkc.parent_column_id) AS from_column,
        OBJECT_SCHEMA_NAME(fk.referenced_object_id) AS to_schema,
        OBJECT_NAME(fk.referenced_object_id) AS to_table,
        COL_NAME(fkc.referenced_object_id, fkc.referenced_column_id) AS to_column
    FROM sys.foreign_keys fk
    JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
    ORDER BY from_schema, from_table, constraint_name
    """

    cursor.execute(query)
    relationships = []
    for row in cursor.fetchall():
        relationships.append(
            {
                "constraint_name": row[0],
                "from_table": f"{row[1]}.{row[2]}",
                "from_column": row[3],
                "to_table": f"{row[4]}.{row[5]}",
                "to_column": row[6],
            }
        )

    return relationships


def execute_query(
    db: DatabaseConnection, query: str, parameters: tuple | None = None
) -> QueryResult:
    """
    Execute a SQL query and return results.

    Args:
        db: Database connection instance
        query: SQL query to execute
        parameters: Optional query parameters for parameterized queries

    Returns:
        QueryResult with data or error information
    """
    try:
        conn = db.connect()
        cursor = conn.cursor()

        if parameters:
            cursor.execute(query, parameters)
        else:
            cursor.execute(query)

        # Check if this is a SELECT query that returns results
        if cursor.description:
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchall()

            # Convert rows to list of dicts
            data = []
            for row in rows:
                row_dict = {}
                for i, col in enumerate(columns):
                    value = row[i]
                    # Handle datetime and other special types
                    if hasattr(value, "isoformat"):
                        value = value.isoformat()
                    row_dict[col] = value
                data.append(row_dict)

            return QueryResult(
                success=True, data=data, columns=columns, row_count=len(data)
            )
        else:
            # Non-SELECT query (INSERT, UPDATE, DELETE)
            conn.commit()
            return QueryResult(success=True, row_count=cursor.rowcount)

    except Exception as e:
        return QueryResult(success=False, error=str(e))


def format_schema_for_llm(
    schemas: list[TableSchema], relationships: list[dict[str, Any]] | None = None
) -> str:
    """
    Format database schema information for LLM consumption.

    Args:
        schemas: List of table schemas
        relationships: Optional list of foreign key relationships

    Returns:
        Formatted string describing the database schema
    """
    output = ["# Database Schema\n"]

    for schema in schemas:
        output.append(f"\n## Table: {schema.table_name}")
        output.append("| Column | Type | Nullable | Primary Key |")
        output.append("|--------|------|----------|-------------|")

        for col in schema.columns:
            type_str = col["data_type"]
            if col.get("max_length"):
                type_str += f"({col['max_length']})"
            elif col.get("numeric_precision"):
                type_str += f"({col['numeric_precision']}"
                if col.get("numeric_scale"):
                    type_str += f",{col['numeric_scale']}"
                type_str += ")"

            output.append(
                f"| {col['name']} | {type_str} | "
                f"{'Yes' if col['is_nullable'] else 'No'} | "
                f"{'Yes' if col['is_primary_key'] else 'No'} |"
            )

    if relationships:
        output.append("\n## Relationships")
        output.append("| From Table | From Column | To Table | To Column |")
        output.append("|------------|-------------|----------|-----------|")
        for rel in relationships:
            output.append(
                f"| {rel['from_table']} | {rel['from_column']} | "
                f"{rel['to_table']} | {rel['to_column']} |"
            )

    return "\n".join(output)
