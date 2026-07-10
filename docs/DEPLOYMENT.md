# Deployment Guide

This guide covers deploying the Carrier Load Automation API to **Google Cloud Run** using Docker.

---

## Prerequisites

1. **Google Cloud Account** with billing enabled
2. **gcloud CLI** installed ([Install Guide](https://cloud.google.com/sdk/docs/install))
3. **Docker** installed locally (for testing)

---

## Quick Deploy (5 minutes)

### Step 1: Authenticate with Google Cloud

```bash
# Login to Google Cloud
gcloud auth login

# Set your project
gcloud config set project YOUR_PROJECT_ID

# Enable required APIs
gcloud services enable run.googleapis.com
gcloud services enable containerregistry.googleapis.com
gcloud services enable artifactregistry.googleapis.com
```

### Step 2: Build and Push Docker Image

```bash
# Navigate to project directory
cd carrier-load-automation

# Set variables
export PROJECT_ID=$(gcloud config get-value project)
export REGION=us-central1
export SERVICE_NAME=carrier-load-api

# Build the Docker image
docker build -t gcr.io/$PROJECT_ID/$SERVICE_NAME:latest .

# Configure Docker for GCR
gcloud auth configure-docker

# Push to Google Container Registry
docker push gcr.io/$PROJECT_ID/$SERVICE_NAME:latest
```

### Step 3: Deploy to Cloud Run

```bash
# Deploy with environment variables
gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME:latest \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=production" \
  --set-env-vars "API__API_KEY=YOUR_SECURE_API_KEY_HERE" \
  --set-env-vars "API__HOST=0.0.0.0" \
  --set-env-vars "API__PORT=8080" \
  --port 8080
```

### Step 4: Get Your Service URL

After deployment, you'll see:
```
Service URL: https://carrier-load-api-xxxxx-uc.a.run.app
```

This is your deployed API URL with automatic HTTPS!

---

## Configuration

### Environment Variables

Set these in Cloud Run or in a `.env` file:

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `ENVIRONMENT` | Yes | Environment mode | `production` |
| `API__API_KEY` | Yes | API key for authentication | `sk_prod_abc123xyz` |
| `API__HOST` | Yes | Host binding | `0.0.0.0` |
| `API__PORT` | Yes | Port (Cloud Run uses 8080) | `8080` |
| `CARRIER_VERIFICATION__PROVIDER` | No | `vies` (default) or `mock` | `vies` |
| `ELEVENLABS__AGENT_ID` | No | Public agent ID for the widget | `agent_abc123` |
| `ELEVENLABS__WEBHOOK_SECRET` | No | Legacy post-call webhook secret | `whsec_...` |

### Generate a Secure API Key

```bash
# Generate a random API key
openssl rand -hex 32
# Output: 7f3d8a2b1c4e5f6a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c9d8e7f6a
```

Use this as your `API__API_KEY` value.

---

## Verify Deployment

### Test Health Endpoint (no auth required)

```bash
curl https://YOUR-SERVICE-URL.run.app/health
```

Expected response:
```json
{"status": "healthy", "timestamp": "2026-03-26T12:00:00.000000"}
```

### Test Protected Endpoint (requires API key)

```bash
curl -X POST https://YOUR-SERVICE-URL.run.app/api/v1/carriers/verify \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_API_KEY" \
  -d '{"vat_id": "DE143454214"}'
```

### Access API Documentation

Open in browser:
```
https://YOUR-SERVICE-URL.run.app/docs
```

### Access Dashboard

The dashboard is at:
```
https://YOUR-SERVICE-URL.run.app/dashboard/
```

Or serve `dashboard/index.html` locally and point it to your API URL.

---

## Update Deployment

To deploy updates:

```bash
# Rebuild image
docker build -t gcr.io/$PROJECT_ID/$SERVICE_NAME:latest .

# Push new image
docker push gcr.io/$PROJECT_ID/$SERVICE_NAME:latest

# Update Cloud Run service
gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME:latest \
  --platform managed \
  --region $REGION
```

---

## One-Click Deploy Script

Save this as `deploy.sh`:

```bash
#!/bin/bash
set -e

# Configuration - EDIT THESE
PROJECT_ID="your-gcp-project-id"
REGION="us-central1"
SERVICE_NAME="carrier-load-api"
API_KEY="your-secure-api-key"

echo "🚀 Deploying Carrier Load Automation API..."

# Build
echo "📦 Building Docker image..."
docker build -t gcr.io/$PROJECT_ID/$SERVICE_NAME:latest .

# Push
echo "⬆️ Pushing to Container Registry..."
docker push gcr.io/$PROJECT_ID/$SERVICE_NAME:latest

# Deploy
echo "🌐 Deploying to Cloud Run..."
gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME:latest \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=production,API__API_KEY=$API_KEY,API__HOST=0.0.0.0,API__PORT=8080" \
  --port 8080

# Get URL
SERVICE_URL=$(gcloud run services describe $SERVICE_NAME --platform managed --region $REGION --format 'value(status.url)')

echo ""
echo "✅ Deployment complete!"
echo "🌍 Service URL: $SERVICE_URL"
echo "📚 API Docs: $SERVICE_URL/docs"
echo "🔑 API Key: $API_KEY"
echo ""
echo "Test with:"
echo "curl $SERVICE_URL/health"
```

Make executable and run:
```bash
chmod +x deploy.sh
./deploy.sh
```

---

## Security Notes

1. **HTTPS**: Cloud Run provides HTTPS automatically - no certificate setup needed
2. **API Key**: All tool endpoints require `X-API-Key` header
3. **CORS**: Configured to allow all origins for POC - restrict in production
4. **No secrets in code**: All sensitive values come from environment variables

---

## Costs

Google Cloud Run pricing (as of 2026):
- **Free tier**: 2 million requests/month, 360,000 GB-seconds
- **Pay-per-use**: Only charged when handling requests
- **Estimated POC cost**: < $5/month for demo usage

---

## Troubleshooting

### "Permission denied" errors
```bash
gcloud auth login
gcloud auth configure-docker
```

### Container fails to start
Check logs:
```bash
gcloud run logs read --service $SERVICE_NAME --region $REGION
```

### API returns 401 Unauthorized
Make sure you're passing the API key:
```bash
curl -H "X-API-Key: YOUR_API_KEY" ...
```

---

## Alternative: Deploy to Railway (Even Simpler)

1. Push code to GitHub
2. Go to [railway.app](https://railway.app)
3. Click "New Project" → "Deploy from GitHub"
4. Select your repo
5. Add environment variables in Railway dashboard
6. Done! Railway auto-detects Dockerfile

---

## Next Steps

After deployment:

1. **Copy your Service URL** (e.g., `https://carrier-load-api-xxx.run.app`)
2. **Configure the ElevenLabs agent's tools** with this URL (see `docs/ELEVENLABS_SETUP.md`)
3. **Test the integration** with a web call
