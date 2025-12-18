# Multi-Agentic SQL Query Architecture

This document describes the architecture and data flow for the Business Query Agent system that uses a custom MCP (Model Context Protocol) Server to answer business questions from Azure SQL databases.

## Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           User Interface                                     │
│                    (ask_business_questions.py)                               │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ Natural Language Question
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Business Query Agent                                  │
│                                                                              │
│  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐       │
│  │  Schema Context  │    │   SQL Generator  │    │ Answer Formatter │       │
│  │  (cached tables, │    │  (Azure OpenAI)  │    │  (Azure OpenAI)  │       │
│  │   columns)       │    │                  │    │                  │       │
│  └──────────────────┘    └──────────────────┘    └──────────────────┘       │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ MCP Tool Calls (JSON-RPC)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          MCP Client                                          │
│                    (mssql_mcp_client.py)                                     │
│                                                                              │
│  • Starts MCP Server as subprocess                                           │
│  • Sends JSON-RPC requests over stdio                                        │
│  • Parses responses and returns results                                      │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ stdio (JSON-RPC 2.0)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       Custom MSSQL MCP Server                                │
│                    (mssql_mcp_server.py)                                     │
│                                                                              │
│  Available Tools:                                                            │
│  ┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐                │
│  │ mssql_connect   │ │ mssql_list_     │ │ mssql_list_     │                │
│  │                 │ │ schemas         │ │ tables          │                │
│  └─────────────────┘ └─────────────────┘ └─────────────────┘                │
│  ┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐                │
│  │ mssql_get_      │ │ mssql_get_      │ │ mssql_execute_  │                │
│  │ table_schema    │ │ sample_data     │ │ query           │                │
│  └─────────────────┘ └─────────────────┘ └─────────────────┘                │
│  ┌─────────────────┐ ┌─────────────────┐                                    │
│  │ mssql_get_      │ │ mssql_          │                                    │
│  │ database_info   │ │ disconnect      │                                    │
│  └─────────────────┘ └─────────────────┘                                    │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ pyodbc + Access Token
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                     DefaultAzureCredential                                   │
│                      (azure-identity)                                        │
│                                                                              │
│  Authentication Chain (tries in order):                                      │
│  1. Environment Variables (AZURE_CLIENT_ID, SECRET, TENANT_ID)              │
│  2. Managed Identity (when running in Azure)                                 │
│  3. Azure CLI (az login)                                                     │
│  4. Visual Studio Code                                                       │
│  5. Azure PowerShell                                                         │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ TLS + Access Token
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Azure SQL Database                                    │
│                 (sqlservicdemo.database.windows.net)                         │
│                                                                              │
│  Database: az-sql-demo                                                       │
│  ┌─────────────────────────────────────────┐                                │
│  │  dbo.product                            │                                │
│  │  ├── Id (int)                           │                                │
│  │  ├── name (varchar)                     │                                │
│  │  ├── sku (int)                          │                                │
│  │  ├── value (money)                      │                                │
│  │  └── quantity (int)                     │                                │
│  └─────────────────────────────────────────┘                                │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Sequence Diagram

```
┌──────┐     ┌───────────────────┐     ┌────────────┐     ┌────────────┐     ┌─────────────┐     ┌──────────┐
│ User │     │ BusinessQueryAgent│     │ MCP Client │     │ MCP Server │     │DefaultCred  │     │Azure SQL │
└──┬───┘     └─────────┬─────────┘     └─────┬──────┘     └─────┬──────┘     └──────┬──────┘     └────┬─────┘
   │                   │                     │                  │                   │                 │
   │ Start Agent       │                     │                  │                   │                 │
   │──────────────────>│                     │                  │                   │                 │
   │                   │                     │                  │                   │                 │
   │                   │ Start Server        │                  │                   │                 │
   │                   │────────────────────>│ subprocess       │                   │                 │
   │                   │                     │─────────────────>│                   │                 │
   │                   │                     │                  │                   │                 │
   │                   │ mssql_connect       │                  │                   │                 │
   │                   │────────────────────>│ JSON-RPC         │                   │                 │
   │                   │                     │─────────────────>│ get_token()       │                 │
   │                   │                     │                  │──────────────────>│                 │
   │                   │                     │                  │   access_token    │                 │
   │                   │                     │                  │<──────────────────│                 │
   │                   │                     │                  │                   │                 │
   │                   │                     │                  │ pyodbc.connect()  │                 │
   │                   │                     │                  │─────────────────────────────────────>│
   │                   │                     │                  │        connected                    │
   │                   │                     │                  │<─────────────────────────────────────│
   │                   │                     │   success        │                   │                 │
   │                   │                     │<─────────────────│                   │                 │
   │                   │   connected         │                  │                   │                 │
   │                   │<────────────────────│                  │                   │                 │
   │                   │                     │                  │                   │                 │
   │                   │ mssql_list_tables   │                  │                   │                 │
   │                   │────────────────────>│─────────────────>│                   │                 │
   │                   │                     │                  │ SELECT FROM       │                 │
   │                   │                     │                  │ INFORMATION_      │                 │
   │                   │                     │                  │ SCHEMA.TABLES     │                 │
   │                   │                     │                  │─────────────────────────────────────>│
   │                   │                     │                  │     table list                      │
   │                   │                     │                  │<─────────────────────────────────────│
   │                   │                     │   tables         │                   │                 │
   │                   │   schema cached     │<─────────────────│                   │                 │
   │                   │<────────────────────│                  │                   │                 │
   │   Ready           │                     │                  │                   │                 │
   │<──────────────────│                     │                  │                   │                 │
   │                   │                     │                  │                   │                 │
   │ "How many         │                     │                  │                   │                 │
   │  products?"       │                     │                  │                   │                 │
   │──────────────────>│                     │                  │                   │                 │
   │                   │                     │                  │                   │                 │
   │                   │ ┌─────────────────────────────────────────────────────────────────────────┐  │
   │                   │ │ Azure OpenAI: Generate SQL from question + schema context              │  │
   │                   │ │ Input: "How many products?" + "Table: dbo.product (Id, name, ...)"     │  │
   │                   │ │ Output: "SELECT COUNT(*) AS total FROM dbo.product"                    │  │
   │                   │ └─────────────────────────────────────────────────────────────────────────┘  │
   │                   │                     │                  │                   │                 │
   │                   │ mssql_execute_query │                  │                   │                 │
   │                   │────────────────────>│ JSON-RPC         │                   │                 │
   │                   │                     │─────────────────>│                   │                 │
   │                   │                     │                  │ cursor.execute()  │                 │
   │                   │                     │                  │─────────────────────────────────────>│
   │                   │                     │                  │   [{total: 100}]                    │
   │                   │                     │                  │<─────────────────────────────────────│
   │                   │                     │   rows           │                   │                 │
   │                   │                     │<─────────────────│                   │                 │
   │                   │   data              │                  │                   │                 │
   │                   │<────────────────────│                  │                   │                 │
   │                   │                     │                  │                   │                 │
   │                   │ ┌─────────────────────────────────────────────────────────────────────────┐  │
   │                   │ │ Azure OpenAI: Format answer from results                               │  │
   │                   │ │ Input: Question + [{total: 100}]                                       │  │
   │                   │ │ Output: "There are 100 products in the database."                      │  │
   │                   │ └─────────────────────────────────────────────────────────────────────────┘  │
   │                   │                     │                  │                   │                 │
   │ "There are 100    │                     │                  │                   │                 │
   │  products..."     │                     │                  │                   │                 │
   │<──────────────────│                     │                  │                   │                 │
   │                   │                     │                  │                   │                 │
```

## Component Details

### 1. Business Query Agent (`ask_business_questions.py`)

The main orchestrator that:
- Manages the lifecycle of MCP client
- Caches database schema for efficient LLM prompts
- Coordinates between MCP tools and Azure OpenAI

```python
async with BusinessQueryAgent() as agent:
    result = await agent.ask("How many products are there?")
    print(result.answer)  # "There are 100 products."
```

### 2. MCP Client (`mssql_mcp_client.py`)

Handles communication with the MCP Server:
- Starts server as subprocess
- Sends JSON-RPC 2.0 requests over stdio
- Provides typed wrapper methods for each tool

```python
async with MSSQLMCPClient() as client:
    await client.connect("server.database.windows.net", "mydb")
    result = await client.execute_query("SELECT COUNT(*) FROM products")
```

### 3. MCP Server (`mssql_mcp_server.py`)

Custom MCP server that exposes SQL query tools:

| Tool | Description |
|------|-------------|
| `mssql_connect` | Connect to Azure SQL using DefaultAzureCredential |
| `mssql_list_schemas` | List all database schemas |
| `mssql_list_tables` | List tables (optionally filtered by schema) |
| `mssql_get_table_schema` | Get column definitions for a table |
| `mssql_get_sample_data` | Get sample rows from a table |
| `mssql_execute_query` | Execute SELECT queries (read-only) |
| `mssql_get_database_info` | Get database metadata |
| `mssql_disconnect` | Close the connection |

### 4. Authentication (DefaultAzureCredential)

Supports multiple authentication methods automatically:

```
┌────────────────────────────────────────────────────────────┐
│              DefaultAzureCredential Chain                  │
├────────────────────────────────────────────────────────────┤
│ 1. EnvironmentCredential                                   │
│    → AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID│
├────────────────────────────────────────────────────────────┤
│ 2. ManagedIdentityCredential                               │
│    → System-assigned or User-assigned Managed Identity     │
│    → Works in Azure VMs, App Service, Functions, AKS       │
├────────────────────────────────────────────────────────────┤
│ 3. AzureCliCredential                                      │
│    → Uses 'az login' credentials                           │
│    → Best for local development                            │
├────────────────────────────────────────────────────────────┤
│ 4. VisualStudioCodeCredential                              │
│    → Uses VS Code Azure extension sign-in                  │
├────────────────────────────────────────────────────────────┤
│ 5. AzurePowerShellCredential                               │
│    → Uses Connect-AzAccount credentials                    │
└────────────────────────────────────────────────────────────┘
```

## Data Flow for a Business Question

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 1: User asks "How many products cost more than $50?"                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 2: Agent sends question + schema to Azure OpenAI                       │
│                                                                              │
│ Prompt:                                                                      │
│ "Given this schema:                                                          │
│   Table: dbo.product                                                         │
│     - Id (int)                                                               │
│     - name (varchar)                                                         │
│     - value (money)                                                          │
│                                                                              │
│  Write SQL to answer: How many products cost more than $50?"                │
│                                                                              │
│ Response: SELECT COUNT(*) AS count FROM dbo.product WHERE value > 50        │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 3: Agent calls MCP tool to execute query                               │
│                                                                              │
│ MCP Request:                                                                 │
│ {                                                                            │
│   "method": "tools/call",                                                    │
│   "params": {                                                                │
│     "name": "mssql_execute_query",                                           │
│     "arguments": {                                                           │
│       "query": "SELECT COUNT(*) AS count FROM dbo.product WHERE value > 50" │
│     }                                                                        │
│   }                                                                          │
│ }                                                                            │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 4: MCP Server executes query on Azure SQL                              │
│                                                                              │
│ MCP Response:                                                                │
│ {                                                                            │
│   "success": true,                                                           │
│   "rows": [{"count": 45}],                                                   │
│   "row_count": 1                                                             │
│ }                                                                            │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 5: Agent sends results to Azure OpenAI for formatting                  │
│                                                                              │
│ Prompt:                                                                      │
│ "Question: How many products cost more than $50?                             │
│  Results: [{"count": 45}]                                                    │
│  Provide a natural language answer."                                         │
│                                                                              │
│ Response: "There are 45 products that cost more than $50."                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 6: Return answer to user                                               │
│                                                                              │
│ QueryResult:                                                                 │
│   question: "How many products cost more than $50?"                          │
│   sql_query: "SELECT COUNT(*) AS count FROM dbo.product WHERE value > 50"   │
│   answer: "There are 45 products that cost more than $50."                   │
│   data: [{"count": 45}]                                                      │
│   success: true                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

## File Structure

```
MCPMultiAgenticImplementation/
├── src/
│   ├── mcp_server/
│   │   ├── __init__.py
│   │   └── mssql_mcp_server.py      # Custom MCP Server with SQL tools
│   │
│   ├── mcp_client/
│   │   ├── __init__.py
│   │   └── mssql_mcp_client.py      # MCP Client (subprocess + JSON-RPC)
│   │
│   └── agents/
│       └── business_query_agent.py   # Agent that uses MCP + OpenAI
│
├── examples/
│   ├── ask_business_questions.py     # Interactive demo
│   ├── test_mcp_connection.py        # Connection test
│   └── test_mcp_standalone.py        # Standalone MCP test
│
├── docs/
│   └── ARCHITECTURE.md               # This document
│
└── .env                              # Environment variables
```

## Environment Variables

```bash
# Azure SQL Connection
AZURE_SQL_SERVER=sqlservicdemo              # Server name (adds .database.windows.net)
AZURE_SQL_DATABASE=az-sql-demo              # Database name

# Azure OpenAI (for SQL generation)
AZURE_OPENAI_ENDPOINT=https://xxx.cognitiveservices.azure.com/
AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-5-chat

# Optional: Service Principal auth (instead of CLI/Managed Identity)
AZURE_CLIENT_ID=xxx
AZURE_CLIENT_SECRET=xxx
AZURE_TENANT_ID=xxx
```

## Running the Demo

```bash
# 1. Ensure you're logged in to Azure
az login

# 2. Activate virtual environment
cd MCPMultiAgenticImplementation
source .venv/bin/activate

# 3. Run the interactive demo
python examples/ask_business_questions.py
```

## Why Custom MCP Server?

The Azure MCP Server (`azmcp`) provides tools for Azure resource management but **does not include query execution tools for MS SQL**. It only has infrastructure tools:

| Azure MCP Server (azmcp) | Our Custom MCP Server |
|-------------------------|----------------------|
| `sql_databases_create` | `mssql_connect` |
| `sql_databases_delete` | `mssql_list_tables` |
| `sql_databases_list` | `mssql_get_table_schema` |
| `sql_servers_list` | `mssql_execute_query` ✨ |
| ❌ No query execution | `mssql_get_sample_data` |

Our custom MCP server fills this gap by providing the query execution capability that agents need to answer business questions.

## Security Considerations

1. **Read-Only Queries**: The MCP server only allows SELECT statements
2. **SQL Injection Prevention**: Dangerous keywords (DROP, DELETE, INSERT, etc.) are blocked
3. **Token-Based Auth**: Uses short-lived access tokens from DefaultAzureCredential
4. **No Credentials Stored**: Credentials are obtained at runtime via Managed Identity or CLI
