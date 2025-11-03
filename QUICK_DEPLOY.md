# Quick Deploy - Staff Monitoring System to Cloud Run

## 🚀 One-Command Deploy

### Windows PowerShell
```powershell
.\deploy-cloudrun.ps1 -ProjectId "your-project-id" -Region "us-central1"
```

### Linux/Mac
```bash
chmod +x deploy-cloudrun.sh && ./deploy-cloudrun.sh your-project-id us-central1
```

## 📦 Files Included

| File | Purpose |
|------|---------|
| `Dockerfile` | Production container image |
| `.dockerignore` | Build optimization |
| `cloudrun_server.py` | HTTP API server |
| `deploy-cloudrun.sh` | Bash deployment script |
| `deploy-cloudrun.ps1` | PowerShell deployment script |
| `CLOUDRUN_DEPLOYMENT.md` | Full documentation |
| `DEPLOYMENT_SUMMARY.md` | Overview & checklist |

## ⚡ Manual Deploy (3 steps)

```bash
# 1. Set project
gcloud config set project YOUR_PROJECT_ID

# 2. Build & push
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

## 🔧 Essential Commands

### Deploy
```bash
gcloud run deploy staff-monitoring --image gcr.io/PROJECT/staff-monitoring
```

### Update Environment Variables
```bash
gcloud run services update staff-monitoring --set-env-vars "KEY=value"
```

### View Logs
```bash
gcloud run services logs tail staff-monitoring --region us-central1
```

### Get Service URL
```bash
gcloud run services describe staff-monitoring --region us-central1 --format 'value(status.url)'
```

### Scale
```bash
gcloud run services update staff-monitoring --min-instances 1 --max-instances 10
```

### Update Resources
```bash
gcloud run services update staff-monitoring --memory 4Gi --cpu 4
```

## 🔌 API Endpoints

- `GET /health` - Health check
- `GET /` - Service info
- `GET /api/metrics` - Get metrics
- `GET /api/cameras` - List cameras
- `POST /api/start` - Start monitoring
- `POST /api/stop` - Stop monitoring

## 📊 Resource Configurations

### Development
```bash
--memory 1Gi --cpu 1 --max-instances 5
```

### Production (Recommended)
```bash
--memory 2Gi --cpu 2 --max-instances 10
```

### High Load
```bash
--memory 4Gi --cpu 4 --max-instances 20
```

## 🐛 Quick Troubleshooting

### Build fails?
```bash
gcloud builds list --limit 5
```

### Service crashes?
```bash
gcloud run services logs read staff-monitoring --filter="severity>=ERROR"
```

### Need to rollback?
```bash
gcloud run services update-traffic staff-monitoring --to-revisions=REVISION_NAME=100
```

## 💰 Cost Management

### Zero idle cost
```bash
--min-instances 0
```

### With CPU boost (faster cold starts)
```bash
--cpu-boost
```

### Lower concurrency (CPU-intensive)
```bash
--concurrency 80
```

## 🔒 Security

### Require authentication
```bash
--no-allow-unauthenticated
```

### Custom service account
```bash
--service-account staff-monitoring-sa@PROJECT.iam.gserviceaccount.com
```

## ✅ Pre-Deploy Checklist

- [ ] GCP project with billing enabled
- [ ] Cloud Run API enabled (`gcloud services enable run.googleapis.com`)
- [ ] gcloud authenticated (`gcloud auth login`)
- [ ] `yolov8x.pt` model file present
- [ ] Environment variables ready
- [ ] Nest API credentials configured

## 📚 Full Documentation

- `CLOUDRUN_DEPLOYMENT.md` - Complete guide
- `DEPLOYMENT_SUMMARY.md` - Detailed overview
- [Cloud Run Docs](https://cloud.google.com/run/docs)

---

**Need help?** Check logs with `gcloud run services logs tail staff-monitoring` 📋
