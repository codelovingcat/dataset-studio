# Dataset Studio — Roadmap

## Current pilot

The Python app includes local SQLite, an optional private PostgreSQL schema, browser uploads,
document extraction, OCR with source preview, AI proposals, role-based review, immutable ZIP
versions, private Kaggle CLI publishing and manual experiment tracking. See [README](README.md)
and [integration guide](INTEGRATIONS.md) for the implemented scope.

The Supabase team mode adds Auth, private Storage, session checks and role policies. A shared release reader supports Hugging Face Datasets offline. See [deployment notes](SUPABASE.md).

## Remaining work

- Isolated processing jobs, identity recovery, retention controls and a hosted team deployment.
- Production monitoring, provider sync, a full experiment registry, semantic overlap and formula-aware extraction.
- Larger multi-workspace deployments require separate isolation and authorization design.

The original milestones below describe target capabilities. No production service or external credentials are bundled.

## V0.1 — Local quality gate
- CSV/JSONL import and UTF-8 normalization, curriculum and question schemas.
- Stable record IDs, source provenance, rights check, independent review status.
- Reject invalid/unapproved records, detect duplicates and exact split overlap.
- Export split JSONL and manifest with SHA-256 checksums. Fail closed.
- Unit tests; next: near-duplicates, PII and academic verification.

## V0.2 — AI-assisted preparation
- PDF/XLSX import, formula-aware OCR, original files preserved.
- Python/FastAPI worker, versioned prompts, structured LLM responses, validation.
- Source extraction, topic/outcome classification, solution generation and review.
- AI proposals never approve themselves. Verify official codes, solutions and source rights.

## V0.3 — Team workspace
- Separate Supabase project, invite-only Auth, private Storage and RLS.
- Tables: workspaces, memberships, datasets, source_files, processing_jobs, records, reviews, prompt_versions, releases, release_records, integration_runs, audit_events.
- Roles: owner (publish), reviewer (independent approval), contributor (drafts), AI engineer (consume approved releases and register experiments).
- Immutable approved releases, provenance, dataset and prompt versions.
- Web UI: upload, processing status, edit, review, quality report, export.
- Do not store live student data or credentials in this public repository.

## V0.4 — Portable training integrations (Kaggle / Colab / local)
- Publish explicitly approved releases as PRIVATE Kaggle datasets using official API.
- Notebook pins exact dataset version, validates manifest hashes.
- Separate dataset publish from GPU training. No auto-training on every upload.
- Colab uses same artifact or short-lived signed download URL.
- Local Python/Jupyter: authenticated export/download of the same immutable release and manifest.
- Define a provider-independent integration adapter contract: publish, verify remote version, fetch metadata and report status. Training is a separate optional capability.
- Credentials server-side / notebook secret store. Never commit them.

## Future adapters — Azure ML / Hugging Face / LM Studio / SageMaker
- Azure Machine Learning Studio: register versioned private data assets and consume them in training jobs; requires workspace and credentials.
- Hugging Face Hub: private dataset/model repositories with pinned revisions.
- LM Studio: local inference and evaluation via API, not the primary fine-tuning engine. Optionally support it as a data-generation provider using reviewed outputs; local connectivity must be configured securely.
- AWS SageMaker: future training adapter using authorized private storage.
- Shared export formats: canonical JSONL, trainer-specific SFT/DPO/CPT/GRPO JSONL, CSV/Parquet when appropriate, ZIP and manifest. No provider-specific changes to canonical data.
- Do not require a Kaggle account for the core application. Publish to each destination only after explicit approval. Record provider, external ID/version, checksum, status and actor.

## V0.5 — Experiments and model registry
- Bilge and Qwen runs have independent IDs and checkpoint chains.
- Record parent checkpoint, immutable dataset version/hash, model revision, trainer, parameters, evaluation metrics.
- Contributors can train concurrently from same checkpoint but cannot merge model weights like source code. Compare and promote a chosen run.
- Regression, leakage, curriculum, factual accuracy, safety and stress tests before release.

## Release gate
Source rights + schema + duplicates + split isolation + independent academic review + PII checks + version manifest. Structural checks alone do not guarantee academic correctness. No unapproved release goes to training.

References: https://github.com/Kaggle/kagglehub ; https://www.kaggle.com/docs/api ; https://supabase.com/docs ; https://learn.microsoft.com/en-us/azure/machine-learning/how-to-create-data-assets ; https://lmstudio.ai/docs/developer/rest
