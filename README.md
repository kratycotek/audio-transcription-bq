# Audio transcription in BigQuery

Turns call recordings (MP4) into transcripts with Gemini, and lets a person check them.

| Folder | What it is |
|---|---|
| [pipeline](pipeline/README.md) | The pipeline. It runs inside BigQuery, and Dataform deploys it |
| [validate-ui](validate-ui/README.md) | A page for listening to calls and approving or rejecting their transcripts |

Run every command from this folder. `just` lists them, and `just setup` installs what they need.

## Checking transcripts

You need [just](https://just.systems), [uv](https://docs.astral.sh/uv/) and the
[gcloud CLI](https://cloud.google.com/sdk/docs/install). Then:

```
just validate-ui
```

## Deploying

GitHub runs all checks on every pull request and on `main`. After a push to `main` that passes, it also deploys the pipeline, once
these two repository variables exist (Settings > Secrets and variables > Actions > Variables):

| Variable | What it is |
|---|---|
| `GCP_IDENTITY_PROVIDER` | `projects/<number>/locations/global/workloadIdentityPools/<pool>/providers/<provider>` |
| `GCP_DEPLOY_ACCOUNT` | The service account that deploys |

They aren't secrets: GitHub signs in without a key. The provider must only accept this repository and its `main` branch. Without
the variables, the deploy is skipped. `just deploy` does the same by hand. A deploy never starts a transcription.
