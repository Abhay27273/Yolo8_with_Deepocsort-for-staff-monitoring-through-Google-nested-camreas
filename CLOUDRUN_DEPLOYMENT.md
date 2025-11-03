# Google Cloud Run Deployment Guide

## Staff Monitoring System - Cloud Run Deployment

### Prerequisites

1. **Google Cloud Account**
   - Active GCP project
   - Billing enabled
   - Cloud Run API enabled

2. **Local Tools**
   - Google Cloud SDK (`gcloud` CLI)
   - Docker (optional, Cloud Build will handle it)

### Quick Deployment

#### Option 1: Using PowerShell (Windows)

```powershell
# Set your GCP project ID
.\deploy-cloudrun.ps1 -ProjectId "your-project-id" -Region "us-central1"
```

#### Option 2: Using Bash (Linux/Mac)

```bash
# Make script executable
chmod +x deploy-cloudrun.sh

# Deploy
./deploy-cloudrun.sh your-project-id us-central1
```

#### Option 3: Manual Deployment

```bash
# 1. Set project
gcloud config set project YOUR_PROJECT_ID

# 2. Enable APIs
gcloud services enable cloudbuild.googleapis.com run.googleapis.com

# 3. Build and push image
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/staff-monitoring

# 4. Deploy to Cloud Run
gcloud run deploy staff-monitoring \
  --image gcr.io/YOUR_PROJECT_ID/staff-monitoring \
  --platform managed \
  --region us-central1 \
  --memory 2Gi \
  --cpu 2 \
  --timeout 300s \
  --max-instances 10 \
  --allow-unauthenticated \
  --port 8080
```

### Configuration

#### Environment Variables

Set via Cloud Run console or CLI:

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --set-env-vars "NEST_PROJECT_ID=your-nest-project,NEST_CLIENT_ID=your-client-id"
```

#### Secrets Management

For sensitive data (API keys, credentials):

```bash
# Create secret
echo -n "your-secret-value" | gcloud secrets create nest-credentials --data-file=-

# Grant access to Cloud Run
gcloud secrets add-iam-policy-binding nest-credentials \
  --member=serviceAccount:YOUR_PROJECT_NUMBER-compute@developer.gserviceaccount.com \
  --role=roles/secretmanager.secretAccessor

# Mount secret
gcloud run services update staff-monitoring \
  --region us-central1 \
  --set-secrets=/secrets/nest-credentials=nest-credentials:latest
```

### Resource Configuration

#### Memory & CPU

- **Development**: 1Gi RAM, 1 CPU
- **Production**: 2Gi RAM, 2 CPUs (recommended)
- **High Load**: 4Gi RAM, 4 CPUs

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --memory 4Gi \
  --cpu 4
```

#### Scaling

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --min-instances 1 \
  --max-instances 20 \
  --concurrency 100
```

### Monitoring & Logging

#### View Logs

```bash
# Real-time logs
gcloud run services logs tail staff-monitoring --region us-central1

# Recent logs
gcloud run services logs read staff-monitoring --region us-central1 --limit 50
```

#### Metrics

Access via Cloud Console:
- Cloud Run → Select service → Metrics tab
- Monitor: CPU, Memory, Request count, Latency

### Health Checks

```bash
# Get service URL
SERVICE_URL=$(gcloud run services describe staff-monitoring \
  --region us-central1 \
  --format 'value(status.url)')

# Health check
curl ${SERVICE_URL}/health

# Response:
# {
#   "status": "healthy",
#   "service": "staff-monitoring",
#   "version": "1.0.0",
#   "monitoring": "active"
# }
```

### API Endpoints

Once deployed, available endpoints:

- `GET /health` - Health check
- `GET /` - Service info
- `GET /api/metrics` - Current monitoring metrics
- `GET /api/cameras` - List available cameras
- `POST /api/start` - Start monitoring
- `POST /api/stop` - Stop monitoring

### Troubleshooting

#### Build Fails

```bash
# Check build logs
gcloud builds list --limit 5

# View specific build
gcloud builds log BUILD_ID
```

#### Deployment Issues

```bash
# Check service status
gcloud run services describe staff-monitoring --region us-central1

# Check revisions
gcloud run revisions list --service staff-monitoring --region us-central1
```

#### Container Crashes

```bash
# View error logs
gcloud run services logs read staff-monitoring \
  --region us-central1 \
  --filter="severity>=ERROR" \
  --limit 100
```

### Cost Optimization

1. **Set Min Instances to 0** (cold starts acceptable)
2. **Use CPU Boost** (faster cold starts, billed per use)
3. **Set Appropriate Memory** (don't over-provision)
4. **Configure Concurrency** (80-100 for CPU-bound tasks)

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --min-instances 0 \
  --cpu-boost \
  --memory 2Gi \
  --concurrency 80
```

### Security

#### Authentication

Enable IAM authentication:

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --no-allow-unauthenticated
```

#### Service Account

Use custom service account with minimal permissions:

```bash
# Create service account
gcloud iam service-accounts create staff-monitoring-sa

# Deploy with custom SA
gcloud run deploy staff-monitoring \
  --service-account staff-monitoring-sa@YOUR_PROJECT_ID.iam.gserviceaccount.com
```

### CI/CD Integration

#### GitHub Actions

```yaml
name: Deploy to Cloud Run

on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - uses: google-github-actions/setup-gcloud@v1
        with:
          project_id: ${{ secrets.GCP_PROJECT_ID }}
          service_account_key: ${{ secrets.GCP_SA_KEY }}
          
      - run: |
          gcloud builds submit --tag gcr.io/${{ secrets.GCP_PROJECT_ID }}/staff-monitoring
          gcloud run deploy staff-monitoring --image gcr.io/${{ secrets.GCP_PROJECT_ID }}/staff-monitoring
```

### Support

For issues or questions:
- Cloud Run Documentation: https://cloud.google.com/run/docs
- GCP Support: https://cloud.google.com/support

### License

See LICENSE file for details.
