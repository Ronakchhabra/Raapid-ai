# Deploying the demo: Cloud Run (API) and Vercel (web)

For a short-lived review link over the **synthetic** sample documents. It is not a setup for real patient data.

```
browser -> Vercel (Next.js, proxies /api/*) -> Cloud Run (FastAPI, one instance) -> Gemini
```

**Status:** the access code, question limit and read-only mode are covered by offline tests. The tunnel below has been
tested. The container build and the Cloud Run deployment have not been run yet.

## Free alternative: a temporary tunnel from your PC

No cloud account or card. The app runs on your machine and a
[Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/)
gives it a public address. Stop any running copy of the app first.

```powershell
$env:CLOUDFLARED = "D:\raapid-cache\bin\cloudflared.exe"   # not needed if cloudflared is on PATH
uv run --no-sync python scripts/share.py                      # or: mingw32-make share
```

It prints the public link and one code per role: viewer (ask), editor (also upload), admin (also delete), with the
question limit switched on. Ctrl+C takes the link down. The link changes on every start, and so do the codes unless
they are set in `.env`. It works only while your PC is on, awake and connected. Cloudflare offers quick tunnels for
testing, without an uptime guarantee. The tunnel, the code screen and live streaming have been tested.

## What the public deployment changes

| Setting | Effect |
|---|---|
| `ACCESS_CODE` | Every API call except health needs the code; the web page asks for it |
| `RATE_LIMIT_PER_HOUR=60` | At most 60 questions an hour, so the Gemini quota cannot be drained |
| `READ_ONLY=true` | Nobody can upload or delete documents |
| One instance | Chat sessions are lost when the service scales to zero; the page starts a new one |

## Cost

Cloud Run has a monthly free allowance; at 2 CPUs and 4 GB it is roughly 25 hours of active request time. It needs a
billing account. Storing the container image (a few GB) can exceed the free storage allowance and cost a small amount
each month. Gemini usage is billed separately. Set a budget alert, and delete everything after the review.

## Before you start

- A Google Cloud account with billing enabled, and a Vercel account.
- [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and Node.js 20.9 or later.
- The documents ingested locally (starting the app once does this), then **stop the app**.

Commands are for PowerShell, run from the repository folder.

## 1. Prepare the document index

```powershell
uv run --no-sync python scripts/prepare_deploy.py
```

It copies the indexed sample documents into `deploy/seed`, and refuses if the store holds anything else.

## 2. Create the Google Cloud project

```powershell
gcloud auth login
$PROJECT = "choose-a-unique-project-id"
gcloud projects create $PROJECT
gcloud config set project $PROJECT
```

In the console, link a billing account to the project and create a budget alert (Billing > Budgets & alerts). Then:

```powershell
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
```

## 3. Store the two secrets

In the console, open **Security > Secret Manager** and create:

| Name | Value |
|---|---|
| `gemini-api-key` | A Gemini API key (preferably a new one used only for this deployment) |
| `access-code` | A long random phrase you will give to reviewers |

Typing them in the console keeps them out of your shell history. Then let the service read them and build:

```powershell
$NUMBER = gcloud projects describe $PROJECT --format="value(projectNumber)"
$SA = "serviceAccount:$NUMBER-compute@developer.gserviceaccount.com"
gcloud projects add-iam-policy-binding $PROJECT --member=$SA --role=roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding $PROJECT --member=$SA --role=roles/run.builder
```

## 4. Deploy the API

```powershell
gcloud run deploy raapid-api --source . --region us-central1 `
  --memory 4Gi --cpu 2 --cpu-boost --min-instances 0 --max-instances 1 --concurrency 10 --timeout 300 `
  --allow-unauthenticated --env-vars-file deploy/cloudrun.env.yaml `
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest,ACCESS_CODE=access-code:latest"
```

Answer `Y` if it asks to create a repository. The first build takes a while because the models are downloaded into the
image. It prints the service URL. Check it:

```powershell
$API = "https://paste-the-service-url"
Invoke-RestMethod "$API/api/health"      # status ok, docs 7, read_only True
Invoke-RestMethod "$API/api/documents"   # must FAIL with 401: the code is required
```

`--allow-unauthenticated` lets Vercel reach the API; the access code is what protects it.

## 5. Deploy the web app

```powershell
cd web
npx vercel login
npx vercel link                              # create a new project; the folder is already web/
npx vercel env add BACKEND_URL production    # paste the Cloud Run URL
npx vercel --prod
cd ..
```

If `BACKEND_URL` changes, deploy again: the proxy rule is fixed at build time.

## 6. Test the live link

1. Open the Vercel URL, enter the access code.
2. Ask the monofilament foot exam question: steps should appear within seconds of the first response, then the answer
   with the diagram. The first request after idle is slow.
3. Ask the metformin question: it should refuse.
4. Ask for the potassium value for MRN SYN-100487: it should pause for your decision.
5. Check that upload and delete are not offered.

## 7. Take it down

```powershell
gcloud run services delete raapid-api --region us-central1
gcloud artifacts repositories delete cloud-run-source-deploy --location us-central1
cd web; npx vercel remove; cd ..
```

Deleting the whole project (`gcloud projects delete $PROJECT`) also removes the secrets. Revoke the deployment's
Gemini key afterwards.

## If something fails

| Symptom | Look at |
|---|---|
| Build fails | The Cloud Build log link printed by the command |
| Container fails to start or is killed | `gcloud run services logs read raapid-api --region us-central1`; if memory, use `--memory 8Gi` |
| Web page says it cannot reach the API | `BACKEND_URL` in Vercel, then redeploy |
| Steps arrive all at once | Compare with a direct call to the Cloud Run URL to find which side buffers |
