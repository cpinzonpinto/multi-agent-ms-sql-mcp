#!/bin/bash
# =============================================================================
# Azure MCP Server - Azure Container Apps Deployment Script
# =============================================================================
#
# This script deploys Azure MCP Server to Azure Container Apps for production use.
#
# Prerequisites:
#   - Azure CLI installed and logged in
#   - Azure Developer CLI (azd) installed
#   - Azure subscription with Owner/Contributor permissions
#
# Usage:
#   ./deploy_azure.sh
# =============================================================================

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

print_banner() {
    echo -e "${BLUE}"
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║      Azure MCP Server - Container Apps Deployment            ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
}

print_success() { echo -e "${GREEN}✅ $1${NC}"; }
print_warning() { echo -e "${YELLOW}⚠️  $1${NC}"; }
print_error() { echo -e "${RED}❌ $1${NC}"; }
print_info() { echo -e "${BLUE}ℹ️  $1${NC}"; }

check_prerequisites() {
    echo "Checking prerequisites..."
    
    # Check Azure CLI
    if ! command -v az &> /dev/null; then
        print_error "Azure CLI is not installed"
        echo "Install from: https://learn.microsoft.com/cli/azure/install-azure-cli"
        exit 1
    fi
    print_success "Azure CLI installed"
    
    # Check Azure Developer CLI
    if ! command -v azd &> /dev/null; then
        print_error "Azure Developer CLI (azd) is not installed"
        echo "Install from: https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd"
        exit 1
    fi
    print_success "Azure Developer CLI installed"
    
    # Check Azure login
    if ! az account show &> /dev/null; then
        print_warning "Not logged in to Azure CLI"
        echo "Running 'az login'..."
        az login
    fi
    print_success "Logged in to Azure"
    
    # Show current subscription
    SUBSCRIPTION=$(az account show --query name -o tsv)
    print_info "Using subscription: $SUBSCRIPTION"
}

clone_template() {
    echo ""
    echo "Setting up deployment template..."
    
    TEMPLATE_DIR="azure-mcp-deployment"
    
    if [ -d "$TEMPLATE_DIR" ]; then
        print_warning "Template directory exists. Removing..."
        rm -rf "$TEMPLATE_DIR"
    fi
    
    # Clone the MCP repository
    echo "Cloning Azure MCP Server template..."
    git clone --depth 1 --filter=blob:none --sparse https://github.com/microsoft/mcp.git "$TEMPLATE_DIR"
    cd "$TEMPLATE_DIR"
    git sparse-checkout set servers/Azure.Mcp.Server/azd-templates/aca-foundry-managed-identity
    
    # Move to template directory
    cd servers/Azure.Mcp.Server/azd-templates/aca-foundry-managed-identity
    
    print_success "Template ready"
}

deploy() {
    echo ""
    echo "Starting deployment..."
    echo ""
    
    # Initialize azd
    echo "Initializing Azure Developer CLI..."
    azd init --no-prompt 2>/dev/null || true
    
    # Deploy
    echo ""
    print_info "You will be prompted for:"
    echo "  - Environment name (e.g., 'mcp-prod')"
    echo "  - Azure region"
    echo "  - Storage Account Resource ID (optional)"
    echo "  - Microsoft Foundry Project Resource ID (optional)"
    echo ""
    
    azd up
    
    # Get outputs
    echo ""
    echo "Deployment outputs:"
    azd env get-values
}

show_next_steps() {
    echo ""
    print_success "Deployment complete!"
    echo ""
    echo "Next steps:"
    echo ""
    echo "1. Get your server URL:"
    echo "   azd env get-values | grep CONTAINER_APP_URL"
    echo ""
    echo "2. Update your .env file:"
    echo "   AZURE_MCP_SERVER_URL=<your-container-app-url>"
    echo ""
    echo "3. Test the connection:"
    echo "   curl <your-container-app-url>/health"
    echo ""
    echo "4. Clean up (when done):"
    echo "   azd down"
    echo ""
}

# =============================================================================
# Main
# =============================================================================

print_banner
check_prerequisites
clone_template
deploy
show_next_steps
