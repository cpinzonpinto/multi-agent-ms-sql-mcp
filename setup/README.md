# Azure MCP Server Setup Guide

This guide covers all methods to set up and host the Azure MCP Server for your multi-agentic SQL solution.

## 🎯 Choose Your Setup Method

| Method | Best For | Complexity | Cost |
|--------|----------|------------|------|
| **VS Code Extension** | Development, local testing | ⭐ Easy | Free |
| **Docker (Local)** | Local development, testing | ⭐⭐ Medium | Free |
| **NPM/npx** | Quick testing, scripting | ⭐ Easy | Free |
| **.NET Tool** | .NET projects | ⭐ Easy | Free |
| **Azure Container Apps** | Production, remote access | ⭐⭐⭐ Advanced | Pay-as-you-go |

---

## Method 1: VS Code Extension (Recommended for Development)

The easiest way to get started - no hosting required!

### Installation

1. **Install the Extension**
   ```
   Open VS Code → Extensions (Ctrl+Shift+X)
   Search: "Azure MCP Server"
   Install: ms-azuretools.vscode-azure-mcp-server
   ```

   Or click: [Install Azure MCP Server](https://marketplace.visualstudio.com/items?itemName=ms-azuretools.vscode-azure-mcp-server)

2. **Sign in to Azure**
   ```
   Cmd/Ctrl + Shift + P → "Azure: Sign In"
   ```

3. **Use with GitHub Copilot**
   - Open Copilot Chat
   - Switch to "Agent" mode
   - The Azure MCP tools are automatically available!

### Example Usage in VS Code
```
User: List all SQL databases in my subscription
Copilot: [Uses mcp_azure_mcp_sql tools automatically]
```

---

## Method 2: Docker (Local Development)

Run Azure MCP Server as a local container.

### Quick Start

```bash
# Pull and run the container
docker run -d \
  --name azure-mcp-server \
  -p 5000:5000 \
  -e AZURE_TENANT_ID="your-tenant-id" \
  mcr.microsoft.com/azure-sdk/azure-mcp:latest \
  server start --transport sse
```

### With Azure CLI Authentication

```bash
# Mount Azure CLI credentials
docker run -d \
  --name azure-mcp-server \
  -p 5000:5000 \
  -v ~/.azure:/root/.azure:ro \
  mcr.microsoft.com/azure-sdk/azure-mcp:latest \
  server start --transport sse
```

### Using Docker Compose

See `docker-compose.yml` in this directory.

```bash
cd setup
docker-compose up -d
```

---

## Method 3: NPM/npx (Quick Testing)

No installation required - run directly with npx.

### Run the Server

```bash
# Start MCP server with SSE transport
npx -y @azure/mcp@latest server start --transport sse

# With specific tools enabled
npx -y @azure/mcp@latest server start --transport sse --tools sql,storage

# List available tools
npx -y @azure/mcp@latest tools list
```

### Install Globally

```bash
npm install -g @azure/mcp@latest

# Then run
azmcp server start --transport sse
```

---

## Method 4: .NET Tool

For .NET developers or integration with .NET projects.

### Installation

```bash
# Install globally
dotnet tool install --global Azure.Mcp

# Or install locally in project
dotnet tool install Azure.Mcp
```

### Run the Server

```bash
# Start server
azmcp server start --transport sse

# With specific port
azmcp server start --transport sse --port 5000
```

---

## Method 5: Azure Container Apps (Production)

Deploy as a remote MCP server for production use with Microsoft Foundry or Copilot Studio.

### Prerequisites

- Azure subscription with Owner permissions
- [Azure Developer CLI (azd)](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd)
- Azure CLI

### Deploy with azd

```bash
# Clone the template
git clone https://github.com/microsoft/mcp.git
cd mcp/servers/Azure.Mcp.Server/azd-templates/aca-foundry-managed-identity

# Deploy
azd up
```

You'll be prompted for:
- **Storage Account Resource ID** (if using storage tools)
- **Microsoft Foundry Project Resource ID** (if integrating with Foundry)

### Get Deployment Outputs

```bash
azd env get-values
```

This returns:
- `CONTAINER_APP_URL` - Your MCP server endpoint
- `ENTRA_APP_CLIENT_ID` - For OAuth authentication

### Clean Up

```bash
azd down
```

---

## 🔧 Configuration

### Environment Variables

| Variable | Description |
|----------|-------------|
| `AZURE_TENANT_ID` | Azure AD tenant ID |
| `AZURE_CLIENT_ID` | Service principal client ID |
| `AZURE_CLIENT_SECRET` | Service principal secret |
| `AZURE_SUBSCRIPTION_ID` | Default subscription |
| `AZURE_MCP_COLLECT_TELEMETRY` | Set to `false` to disable telemetry |

### Available Tool Namespaces

```bash
# List all available tools
azmcp tools list

# Common namespaces:
# - sql       : Azure SQL Database operations
# - storage   : Azure Storage operations
# - monitor   : Azure Monitor/Log Analytics
# - keyvault  : Key Vault operations
# - cosmos    : Cosmos DB operations
```

---

## 🧪 Testing Your Setup

### Test with MCP Inspector

```bash
# Install MCP Inspector
npx @modelcontextprotocol/inspector

# Connect to your server
# Transport: SSE or Streamable HTTP
# URL: http://localhost:5000/mcp (or your container app URL)
```

### Test with curl

```bash
# List tools
curl http://localhost:5000/mcp/tools/list

# Health check
curl http://localhost:5000/health
```

### Test with Python

```python
from agent_framework import MCPStreamableHTTPTool

async with MCPStreamableHTTPTool(
    name="Azure MCP",
    url="http://localhost:5000/mcp",
) as mcp:
    print(f"Connected! Tools: {[t.name for t in mcp.functions]}")
```

---

## 🔐 Authentication

### For Local Development

1. **Azure CLI** (Recommended)
   ```bash
   az login
   ```

2. **Environment Variables**
   ```bash
   export AZURE_TENANT_ID="..."
   export AZURE_CLIENT_ID="..."
   export AZURE_CLIENT_SECRET="..."
   ```

### For Production (Container Apps)

The template uses **Managed Identity** for secure authentication:
- Container App gets a system-assigned managed identity
- Identity is granted necessary RBAC roles
- No secrets to manage!

---

## 📚 Resources

- [Azure MCP Server Documentation](https://learn.microsoft.com/azure/developer/azure-mcp-server/)
- [GitHub Repository](https://github.com/microsoft/mcp)
- [MCP Commands Reference](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/docs/azmcp-commands.md)
- [Troubleshooting Guide](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/TROUBLESHOOTING.md)
