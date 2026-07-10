#!/bin/bash
# deploy-gcp.sh - Deploy to Google Cloud Run
set -e

# =============================================================================
# CONFIGURATION - Edit these values
# =============================================================================
PROJECT_ID="${GCP_PROJECT_ID:-your-project-id}"
REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="carrier-load-api"
API_KEY="${API_KEY:-$(openssl rand -hex 32)}"

# =============================================================================
# Colors for output
# =============================================================================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}🚀 Deploying Carrier Load Automation API to Google Cloud Run${NC}"
echo "============================================================"
echo "Project:  $PROJECT_ID"
echo "Region:   $REGION"
echo "Service:  $SERVICE_NAME"
echo ""

# =============================================================================
# Pre-flight checks
# =============================================================================
echo -e "${YELLOW}📋 Pre-flight checks...${NC}"

# Check if gcloud is installed
if ! command -v gcloud &> /dev/null; then
    echo -e "${RED}❌ gcloud CLI not found. Install from: https://cloud.google.com/sdk/docs/install${NC}"
    exit 1
fi

# Check if docker is installed
if ! command -v docker &> /dev/null; then
    echo -e "${RED}❌ Docker not found. Install from: https://docs.docker.com/get-docker/${NC}"
    exit 1
fi

# Check if logged in to gcloud
if ! gcloud auth print-identity-token &> /dev/null; then
    echo -e "${YELLOW}🔑 Not logged in to gcloud. Running 'gcloud auth login'...${NC}"
    gcloud auth login
fi

# Set project
gcloud config set project $PROJECT_ID

# Enable required APIs
echo -e "${YELLOW}🔧 Enabling required APIs...${NC}"
gcloud services enable run.googleapis.com containerregistry.googleapis.com --quiet

# =============================================================================
# Build and Push
# =============================================================================
echo ""
echo -e "${YELLOW}📦 Building Docker image...${NC}"
docker build -t gcr.io/$PROJECT_ID/$SERVICE_NAME:latest .

echo ""
echo -e "${YELLOW}🔐 Configuring Docker for GCR...${NC}"
gcloud auth configure-docker --quiet

echo ""
echo -e "${YELLOW}⬆️  Pushing image to Container Registry...${NC}"
docker push gcr.io/$PROJECT_ID/$SERVICE_NAME:latest

# =============================================================================
# Deploy
# =============================================================================
echo ""
echo -e "${YELLOW}🌐 Deploying to Cloud Run...${NC}"
gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME:latest \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=production" \
  --set-env-vars "API__API_KEY=$API_KEY" \
  --set-env-vars "API__HOST=0.0.0.0" \
  --port 8080 \
  --memory 512Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 10 \
  --quiet

# =============================================================================
# Get Service URL
# =============================================================================
SERVICE_URL=$(gcloud run services describe $SERVICE_NAME \
  --platform managed \
  --region $REGION \
  --format 'value(status.url)')

# =============================================================================
# Output
# =============================================================================
echo ""
echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}✅ DEPLOYMENT SUCCESSFUL!${NC}"
echo -e "${GREEN}============================================================${NC}"
echo ""
echo -e "🌍 ${GREEN}Service URL:${NC}  $SERVICE_URL"
echo -e "📚 ${GREEN}API Docs:${NC}     $SERVICE_URL/docs"
echo -e "💚 ${GREEN}Health:${NC}       $SERVICE_URL/health"
echo ""
echo -e "🔑 ${YELLOW}API Key:${NC}      $API_KEY"
echo ""
echo "Save this API key! You'll need it for ElevenLabs tool configuration."
echo ""
echo -e "${YELLOW}Test the deployment:${NC}"
echo "  curl $SERVICE_URL/health"
echo ""
echo "  curl -X POST $SERVICE_URL/api/v1/carriers/verify \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -H 'X-API-Key: $API_KEY' \\"
echo "    -d '{\"vat_id\": \"DE143454214\"}'"
echo ""

# Save deployment info
cat > .deployment-info << EOF
# Deployment Info - $(date)
SERVICE_URL=$SERVICE_URL
API_KEY=$API_KEY
PROJECT_ID=$PROJECT_ID
REGION=$REGION
SERVICE_NAME=$SERVICE_NAME
EOF

echo -e "${GREEN}Deployment info saved to .deployment-info${NC}"
