# Multi-Agent SQL Query Solution with MCP

A multi-agentic solution for answering business questions from Azure SQL databases using a **Custom MCP (Model Context Protocol) Server** with **DefaultAzureCredential** (Managed Identity) authentication.

## 🎯 Features

- **Natural Language to SQL**: Convert questions like "How many products are there?" to optimized SQL queries
- **Custom MCP Server**: Purpose-built MCP server for SQL query execution (fills gap in Azure MCP)
- **DefaultAzureCredential**: Supports Managed Identity, Azure CLI, VS Code, and more
- **Schema Discovery**: Automatically discovers database structure via MCP tools
- **AI-Powered Answers**: Uses Azure OpenAI to generate SQL and format human-readable answers
- **Read-Only Safety**: Only SELECT queries allowed, with SQL injection prevention

## 🏗️ Architecture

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
│  │  (cached tables) │    │  (Azure OpenAI)  │    │  (Azure OpenAI)  │       │
│  └──────────────────┘    └──────────────────┘    └──────────────────┘       │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ MCP Tool Calls (JSON-RPC)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       Custom MSSQL MCP Server                                │
│                                                                              │
│  Tools: mssql_connect | mssql_list_tables | mssql_execute_query | ...       │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │ DefaultAzureCredential (Managed Identity)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Azure SQL Database                                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 📋 Prerequisites

- Python 3.10+
- Azure CLI (`az login` for local development)
- Azure SQL Database with Azure AD authentication enabled
- Azure OpenAI Service
- ODBC Driver 18 for SQL Server

## 🚀 Quick Start

### 1. Clone and Install

```bash
git clone https://github.com/your-username/MCPMultiAgenticImplementation.git
cd MCPMultiAgenticImplementation

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install ODBC Driver (macOS)
brew install unixodbc
brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Edit `.env`:
```env
# Azure SQL Database
AZURE_SQL_SERVER=your-server              # Will add .database.windows.net automatically
AZURE_SQL_DATABASE=your-database

# Azure OpenAI (for SQL generation)
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-4o

# Optional: Service Principal (if not using CLI/Managed Identity)
# AZURE_CLIENT_ID=xxx
# AZURE_CLIENT_SECRET=xxx
# AZURE_TENANT_ID=xxx
```

### 3. Login to Azure (for local development)

```bash
az login
```

### 4. Run the Demo

```bash
python examples/ask_business_questions.py
```

## 📖 Usage Example

```
╔══════════════════════════════════════════════════════════════════════╗
║         Business Query Agent - Ask Questions in Natural Language     ║
╚══════════════════════════════════════════════════════════════════════╝

🔌 Connecting to sqlservicdemo/az-sql-demo...
   ✅ Connected using DefaultAzureCredential
   ✅ Azure OpenAI initialized

📋 Discovering database schema...
   • dbo.product (5 columns)

🔹 Your question: How many products are there?

🤔 Analyzing your question...

📝 Generated SQL:
   SELECT COUNT(*) AS total_products FROM dbo.product

💡 Answer:
   There are 100 products in the database.
```

## 🔧 MCP Server Tools

The custom MCP server provides these tools:

| Tool | Description |
|------|-------------|
| `mssql_connect` | Connect using DefaultAzureCredential (Managed Identity) |
| `mssql_list_schemas` | List all database schemas |
| `mssql_list_tables` | List tables (optionally filtered by schema) |
| `mssql_get_table_schema` | Get column definitions for a table |
| `mssql_get_sample_data` | Get sample rows from a table |
| `mssql_execute_query` | Execute SELECT queries (read-only) |
| `mssql_get_database_info` | Get database metadata |
| `mssql_disconnect` | Close the connection |

## 🔐 Authentication

Uses `DefaultAzureCredential` which tries these methods in order:

1. **Environment Variables** - `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_TENANT_ID`
2. **Managed Identity** - When running in Azure (VMs, App Service, Functions, AKS)
3. **Azure CLI** - Local development with `az login`
4. **Visual Studio Code** - VS Code Azure extension sign-in
5. **Azure PowerShell** - `Connect-AzAccount` credentials

## 📁 Project Structure

```
MCPMultiAgenticImplementation/
├── src/
│   ├── mcp_server/
│   │   └── mssql_mcp_server.py      # Custom MCP Server with SQL tools
│   ├── mcp_client/
│   │   └── mssql_mcp_client.py      # MCP Client (subprocess + JSON-RPC)
│   └── agents/
│       └── business_query_agent.py   # Agent using MCP + OpenAI
├── examples/
│   ├── ask_business_questions.py     # Interactive demo ⭐
│   ├── test_mcp_connection.py        # Connection test
│   └── test_mcp_standalone.py        # Standalone MCP test
├── docs/
│   └── ARCHITECTURE.md               # Detailed architecture docs
├── .env.example                      # Environment template
├── requirements.txt                  # Python dependencies
└── README.md                         # This file
```

## 🧪 Testing

```bash
# Test direct connection with DefaultAzureCredential
python examples/test_mcp_connection.py

# Test MCP server standalone
python examples/test_mcp_standalone.py

# Run interactive demo
python examples/ask_business_questions.py
```

## 🔒 Security

- **Read-Only**: Only SELECT statements are allowed
- **SQL Injection Prevention**: Dangerous keywords blocked (DROP, DELETE, INSERT, etc.)
- **Token-Based Auth**: Short-lived access tokens from DefaultAzureCredential
- **No Stored Credentials**: Credentials obtained at runtime via Managed Identity or CLI

## 🤔 Why Custom MCP Server?

The Azure MCP Server (`azmcp`) provides tools for Azure resource management but **does not include query execution tools for MS SQL**. It only has infrastructure tools like `sql_databases_create`, `sql_databases_list`, etc.

Our custom MCP server fills this gap by providing the query execution capability that agents need to answer business questions.

## 📄 License

MIT License - see [LICENSE](LICENSE) for details.

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request
