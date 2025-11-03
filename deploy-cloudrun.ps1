# Google Cloud Run Deployment Script (PowerShell)
# Usage: .\deploy-cloudrun.ps1 -ProjectId "your-project-id" -Region "us-central1"

param(
    [string]$ProjectId = "your-gcp-project-id",
    [string]$Region = "us-central1",
    [string]$ServiceName = "staff-monitoring"
)

$ErrorActionPreference = "Stop"

# Configuration
$ImageName = "gcr.io/$ProjectId/$ServiceName"
$Memory = "2Gi"
$CPU = "2"
$MaxInstances = "10"
$MinInstances = "0"
$Timeout = "300s"
$Concurrency = "80"

Write-Host "==================================================" -ForegroundColor Green
Write-Host "  Staff Monitoring System - Cloud Run Deployment" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
Write-Host ""

# Check if gcloud is installed
try {
    $null = Get-Command gcloud -ErrorAction Stop
} catch {
    Write-Host "Error: gcloud CLI is not installed" -ForegroundColor Red
    Write-Host "Install from: https://cloud.google.com/sdk/docs/install"
    exit 1
}

# Set project
Write-Host "Setting GCP project to: $ProjectId" -ForegroundColor Yellow
gcloud config set project $ProjectId

# Enable required APIs
Write-Host "Enabling required APIs..." -ForegroundColor Yellow
gcloud services enable `
    cloudbuild.googleapis.com `
    run.googleapis.com `
    containerregistry.googleapis.com `
    artifactregistry.googleapis.com

# Build container image
Write-Host "Building container image..." -ForegroundColor Yellow
gcloud builds submit --tag $ImageName .

# Deploy to Cloud Run
Write-Host "Deploying to Cloud Run..." -ForegroundColor Yellow
gcloud run deploy $ServiceName `
    --image $ImageName `
    --platform managed `
    --region $Region `
    --memory $Memory `
    --cpu $CPU `
    --timeout $Timeout `
    --concurrency $Concurrency `
    --min-instances $MinInstances `
    --max-instances $MaxInstances `
    --port 8080 `
    --allow-unauthenticated `
    --set-env-vars "PYTHONUNBUFFERED=1,OMP_NUM_THREADS=4" `
    --cpu-boost

# Get service URL
$ServiceUrl = gcloud run services describe $ServiceName `
    --platform managed `
    --region $Region `
    --format 'value(status.url)'

Write-Host ""
Write-Host "==================================================" -ForegroundColor Green
Write-Host "  Deployment Complete!" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
Write-Host "Service URL: $ServiceUrl" -ForegroundColor Green
Write-Host "Health Check: $ServiceUrl/health" -ForegroundColor Yellow
Write-Host ""
Write-Host "Monitor logs:" -ForegroundColor Yellow
Write-Host "gcloud run services logs read $ServiceName --region $Region"
Write-Host ""
