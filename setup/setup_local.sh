#!/bin/bash
# =============================================================================
# Azure MCP Server - Local Setup Script
# =============================================================================
#
# This script sets up Azure MCP Server locally using your preferred method.
#
# Usage:
#   ./setup_local.sh [method]
#
# Methods:
#   docker  - Run via Docker (recommended)
#   npm     - Run via npx/npm
#   dotnet  - Run via .NET tool
#
# Prerequisites:
#   - Azure CLI installed and logged in (az login)
#   - Docker (for docker method)
#   - Node.js 18+ (for npm method)
#   - .NET 8+ (for dotnet method)
# =============================================================================

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default port
MCP_PORT=${MCP_PORT:-5000}

print_banner() {
    echo -e "${BLUE}"
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║           Azure MCP Server - Local Setup                     ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

check_azure_login() {
    echo "Checking Azure CLI login status..."
    if az account show &> /dev/null; then
        ACCOUNT=$(az account show --query name -o tsv)
        print_success "Logged in to Azure: $ACCOUNT"
        return 0
    else
        print_warning "Not logged in to Azure CLI"
        echo "Please run: az login"
        return 1
    fi
}

setup_docker() {
    echo ""
    echo "🐳 Setting up Azure MCP Server via Docker..."
    echo ""
    
    # Check if Docker is installed
    if ! command -v docker &> /dev/null; then
        print_error "Docker is not installed. Please install Docker first."
        exit 1
    fi
    
    # Check if Docker is running
    if ! docker info &> /dev/null; then
        print_error "Docker daemon is not running. Please start Docker."
        exit 1
    fi
    
    print_success "Docker is available"
    
    # Pull latest image
    echo "Pulling latest Azure MCP Server image..."
    docker pull mcr.microsoft.com/azure-sdk/azure-mcp:latest
    
    # Stop existing container if running
    if docker ps -q -f name=azure-mcp-server &> /dev/null; then
        echo "Stopping existing container..."
        docker stop azure-mcp-server &> /dev/null || true
        docker rm azure-mcp-server &> /dev/null || true
    fi
    
    # Run container with Azure CLI credentials mounted
    echo "Starting Azure MCP Server container..."
    docker run -d \
        --name azure-mcp-server \
        -p ${MCP_PORT}:5000 \
        -v ${HOME}/.azure:/root/.azure:ro \
        mcr.microsoft.com/azure-sdk/azure-mcp:latest \
        server start --transport sse --port 5000
    
    # Wait for container to be ready
    echo "Waiting for server to be ready..."
    sleep 5
    
    # Check if running
    if docker ps -q -f name=azure-mcp-server &> /dev/null; then
        print_success "Azure MCP Server is running!"
        echo ""
        echo "📍 Server URL: http://localhost:${MCP_PORT}"
        echo "📍 MCP Endpoint: http://localhost:${MCP_PORT}/mcp"
        echo ""
        echo "To view logs:  docker logs -f azure-mcp-server"
        echo "To stop:       docker stop azure-mcp-server"
    else
        print_error "Failed to start container. Check logs with: docker logs azure-mcp-server"
        exit 1
    fi
}

setup_npm() {
    echo ""
    echo "📦 Setting up Azure MCP Server via NPM..."
    echo ""
    
    # Check if Node.js is installed
    if ! command -v node &> /dev/null; then
        print_error "Node.js is not installed. Please install Node.js 18+."
        exit 1
    fi
    
    NODE_VERSION=$(node -v | cut -d'v' -f2 | cut -d'.' -f1)
    if [ "$NODE_VERSION" -lt 18 ]; then
        print_error "Node.js 18+ is required. Current version: $(node -v)"
        exit 1
    fi
    
    print_success "Node.js $(node -v) is available"
    
    echo "Starting Azure MCP Server..."
    echo "Press Ctrl+C to stop"
    echo ""
    echo "📍 Server will be available at: http://localhost:${MCP_PORT}/mcp"
    echo ""
    
    # Run with npx
    npx -y @azure/mcp@latest server start --transport sse --port ${MCP_PORT}
}

setup_dotnet() {
    echo ""
    echo "🔷 Setting up Azure MCP Server via .NET..."
    echo ""
    
    # Check if .NET is installed
    if ! command -v dotnet &> /dev/null; then
        print_error ".NET SDK is not installed. Please install .NET 8+."
        exit 1
    fi
    
    DOTNET_VERSION=$(dotnet --version | cut -d'.' -f1)
    if [ "$DOTNET_VERSION" -lt 8 ]; then
        print_warning ".NET 8+ is recommended. Current version: $(dotnet --version)"
    fi
    
    print_success ".NET $(dotnet --version) is available"
    
    # Install the tool
    echo "Installing Azure.Mcp tool..."
    dotnet tool install --global Azure.Mcp 2>/dev/null || dotnet tool update --global Azure.Mcp
    
    print_success "Azure.Mcp tool installed"
    
    echo ""
    echo "Starting Azure MCP Server..."
    echo "Press Ctrl+C to stop"
    echo ""
    echo "📍 Server will be available at: http://localhost:${MCP_PORT}/mcp"
    echo ""
    
    # Run the server
    azmcp server start --transport sse --port ${MCP_PORT}
}

show_usage() {
    echo "Usage: $0 [method]"
    echo ""
    echo "Methods:"
    echo "  docker  - Run via Docker container (recommended)"
    echo "  npm     - Run via npx/npm"
    echo "  dotnet  - Run via .NET tool"
    echo ""
    echo "Environment variables:"
    echo "  MCP_PORT - Server port (default: 5000)"
    echo ""
    echo "Examples:"
    echo "  $0 docker"
    echo "  MCP_PORT=8080 $0 npm"
}

# =============================================================================
# Main
# =============================================================================

print_banner

# Check Azure login first
check_azure_login || exit 1

# Parse arguments
METHOD=${1:-docker}

case $METHOD in
    docker)
        setup_docker
        ;;
    npm)
        setup_npm
        ;;
    dotnet)
        setup_dotnet
        ;;
    help|--help|-h)
        show_usage
        ;;
    *)
        print_error "Unknown method: $METHOD"
        show_usage
        exit 1
        ;;
esac

echo ""
print_success "Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Update your .env file with: AZURE_MCP_SERVER_URL=http://localhost:${MCP_PORT}"
echo "  2. Run the multi-agent SQL solution: python main.py"
echo ""
