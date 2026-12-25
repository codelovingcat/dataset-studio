# Dataset Studio — Roadmap

Status: development started; no production deployment or external credentials configured.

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
- Roles: owner (publish), reviewer (independent approval), contributor (drafts).
- Immutable approved releases, provenance, dataset and prompt versions.
- Web UI: upload, processing status, edit, review, quality report, export.
- Do not store live student data or credentials in this public repository.

## V0.4 — Kaggle / Colab
- Publish explicitly approved releases as PRIVATE Kaggle datasets using official API.
- Notebook pins exact dataset version, validates manifest hashes.
- Separate dataset publish from GPU training. No auto-training on every upload.
- Colab uses same artifact or short-lived signed download URL.
- Credentials server-side / notebook secret store. Never commit them.

## V0.5 — Experiments and model registry
- Bilge and Qwen runs have independent IDs and checkpoint chains.
- Record parent checkpoint, immutable dataset version/hash, model revision, trainer, parameters, evaluation metrics.
- Contributors can train concurrently from same checkpoint but cannot merge model weights like source code. Compare and promote a chosen run.
- Regression, leakage, curriculum, factual accuracy, safety and stress tests before release.

## Release gate
Source rights + schema + duplicates + split isolation + independent academic review + PII checks + version manifest. Structural checks alone do not guarantee academic correctness. No unapproved release goes to training.

References: https://github.com/Kaggle/kagglehub ; https://www.kaggle.com/docs/api ; https://supabase.com/docs
