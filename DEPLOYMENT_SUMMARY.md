# Staff Monitoring System - Cloud Run Deployment Package

## 📦 Files Created

### Core Deployment Files

1. **Dockerfile** - Multi-stage production-ready container
   - Python 3.11 slim base image
   - Optimized layer caching
   - Non-root user for security
   - Health checks included
   - Production WSGI server (Gunicorn)

2. **.dockerignore** - Excludes unnecessary files from build
   - Reduces image size
   - Faster builds
   - Security (excludes .env, logs, etc.)

3. **cloudrun_server.py** - Flask HTTP server for Cloud Run
   - RESTful API endpoints
   - Health check endpoint
   - Graceful shutdown handling
   - Thread-safe monitoring system integration

### Deployment Scripts

4. **deploy-cloudrun.sh** (Linux/Mac)
   - Automated deployment script
   - Enables required GCP APIs
   - Builds and pushes container
   - Deploys to Cloud Run
   - Outputs service URL

5. **deploy-cloudrun.ps1** (Windows PowerShell)
   - Same functionality as bash script
   - PowerShell-native implementation
   - Color-coded output

6. **CLOUDRUN_DEPLOYMENT.md** - Complete deployment guide
   - Prerequisites
   - Quick start instructions
   - Configuration options
   - Monitoring and troubleshooting
   - Security best practices
   - CI/CD integration examples

## 🚀 Quick Start

### Option 1: Windows (PowerShell)

```powershell
# Deploy to Cloud Run
.\deploy-cloudrun.ps1 -ProjectId "your-gcp-project-id" -Region "us-central1"
```

### Option 2: Linux/Mac (Bash)

```bash
# Make executable
chmod +x deploy-cloudrun.sh

# Deploy
./deploy-cloudrun.sh your-gcp-project-id us-central1
```

### Option 3: Manual Steps

```bash
# 1. Configure gcloud
gcloud config set project YOUR_PROJECT_ID

# 2. Build image
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/staff-monitoring

# 3. Deploy
gcloud run deploy staff-monitoring \
  --image gcr.io/YOUR_PROJECT_ID/staff-monitoring \
  --platform managed \
  --region us-central1 \
  --memory 2Gi \
  --cpu 2 \
  --allow-unauthenticated
```

## 📋 Prerequisites

1. **Google Cloud Project**
   - Active GCP project with billing enabled
   - Cloud Run API enabled
   - Container Registry/Artifact Registry enabled

2. **Local Setup**
   - Google Cloud SDK installed
   - Authenticated with `gcloud auth login`
   - Docker (optional - Cloud Build handles it)

3. **Application Configuration**
   - Nest API credentials configured
   - Required environment variables set
   - YOLOv8 model file (yolov8x.pt) present

## 🔧 Configuration

### Environment Variables

Set in Cloud Run console or via CLI:

```bash
gcloud run services update staff-monitoring \
  --region us-central1 \
  --set-env-vars "NEST_PROJECT_ID=xxx,NEST_CLIENT_ID=xxx,NEST_CLIENT_SECRET=xxx"
```

### Resource Limits

**Development:**
- Memory: 1Gi
- CPU: 1
- Max Instances: 5

**Production (Recommended):**
- Memory: 2Gi
- CPU: 2
- Max Instances: 10

**High Load:**
- Memory: 4Gi
- CPU: 4
- Max Instances: 20

## 🔌 API Endpoints

Once deployed, your service will expose:

- `GET /health` - Health check (for load balancers)
- `GET /` - Service information
- `GET /api/metrics` - Current monitoring metrics
- `GET /api/cameras` - List available cameras
- `POST /api/start` - Start monitoring (body: {camera_id: "xxx"})
- `POST /api/stop` - Stop monitoring

Example:

```bash
# Get service URL
SERVICE_URL=$(gcloud run services describe staff-monitoring \
  --region us-central1 --format 'value(status.url)')

# Health check
curl ${SERVICE_URL}/health

# Start monitoring
curl -X POST ${SERVICE_URL}/api/start \
  -H "Content-Type: application/json" \
  -d '{"camera_id": "outdoor-camera-1"}'

# Get metrics
curl ${SERVICE_URL}/api/metrics
```

## 📊 Monitoring

### Logs

```bash
# Real-time logs
gcloud run services logs tail staff-monitoring --region us-central1

# Filter errors
gcloud run services logs read staff-monitoring \
  --region us-central1 \
  --filter="severity>=ERROR"
```

### Metrics

Access via GCP Console:
- Cloud Run → Services → staff-monitoring → Metrics
- Monitor: CPU, Memory, Request count, Latency, Error rate

## 🔒 Security Features

1. **Non-root Container** - Runs as `appuser` (UID 1000)
2. **Minimal Base Image** - Python 3.11 slim (reduces attack surface)
3. **Health Checks** - Automated container health monitoring
4. **Environment Isolation** - Secrets via Secret Manager
5. **IAM Integration** - Optional authentication via Cloud IAM

## 💰 Cost Optimization

Cloud Run pricing is based on:
- CPU and memory allocation
- Request duration
- Number of requests
- Idle time (when min-instances > 0)

**Tips:**
1. Set `min-instances: 0` to avoid idle charges
2. Use CPU boost for faster cold starts
3. Right-size memory (2Gi recommended)
4. Set appropriate concurrency (80-100)

## 🐛 Troubleshooting

### Build Fails

```bash
# View build logs
gcloud builds list --limit 5
gcloud builds log <BUILD_ID>
```

### Container Crashes

```bash
# Check logs
gcloud run services logs read staff-monitoring \
  --region us-central1 \
  --limit 100
```

### Slow Performance

1. Increase memory allocation
2. Add more CPUs
3. Enable CPU boost
4. Check for YOLO model loading time

### Connection Issues

1. Verify Nest API credentials
2. Check network egress settings
3. Ensure firewall rules allow outbound connections

## 📚 Additional Resources

- [Cloud Run Documentation](https://cloud.google.com/run/docs)
- [Docker Best Practices](https://docs.docker.com/develop/dev-best-practices/)
- [Python on Cloud Run](https://cloud.google.com/run/docs/quickstarts/build-and-deploy/deploy-python-service)

## 🔄 CI/CD Integration

See `CLOUDRUN_DEPLOYMENT.md` for:
- GitHub Actions workflow
- GitLab CI pipeline
- Cloud Build triggers

## 📝 Next Steps

1. Deploy using one of the methods above
2. Configure environment variables
3. Test health endpoint
4. Start monitoring via API
5. Set up alerting and monitoring dashboards

## ✅ Production Checklist

- [ ] GCP project created with billing
- [ ] Cloud Run API enabled
- [ ] Nest API credentials configured
- [ ] Environment variables set
- [ ] Resource limits configured
- [ ] Monitoring/alerting set up
- [ ] Health checks passing
- [ ] Security review completed
- [ ] Backup/disaster recovery plan
- [ ] Documentation updated

## 📧 Support

For deployment issues:
- Check logs first: `gcloud run services logs read staff-monitoring`
- Review Cloud Run documentation
- Open issue in repository

---

**Ready to deploy!** Run the deployment script for your platform and your Staff Monitoring System will be live on Cloud Run in minutes. 🚀
