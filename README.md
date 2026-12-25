# Dataset Studio

A quality-controlled dataset preparation workspace for training educational AI models.

**Current status:** initial local structural validator, export and unit test source. AI extraction, team UI, Supabase and Kaggle publishing are planned, not connected. See [ROADMAP.md](ROADMAP.md).

## Run locally (Python 3.10+; no dependencies)
```powershell
git clone https://github.com/codelovingcat/dataset-studio.git
cd dataset-studio
python -m unittest -v
python validator.py data/questions.jsonl --kind question --output exports/v0.1
```

CSV and JSONL supported. Output directory must not exist. Required fields for all records:
`id, subject, topic, source_ref, rights_status, review_status, prepared_by, reviewed_by, split`.
Use `VERIFIED` and `APPROVED` only after actual checks. Split is train, validation or test.
- Question: `question_text, correct_answer, solution`.
- Curriculum: `grade, curriculum_version, learning_outcome`.

Example (synthetic, for local testing only):
```json
{"id":"DEMO_001","subject":"Mathematics","topic":"Arithmetic","source_ref":"original/demo","rights_status":"VERIFIED","review_status":"APPROVED","prepared_by":"author","reviewed_by":"reviewer","split":"train","question_text":"2 + 2?","correct_answer":"4","solution":"Add two and two."}
```

The output contains split JSONL files and a manifest of counts and SHA-256 hashes. This is canonical structured data, not a trainer-specific chat format. Structural checks cannot establish actual licensing, reviewer identity, academic accuracy, semantic duplicate leakage or privacy. Do not use it as a production release gate without additional controls.

## Security
Public source repository: never commit raw educational materials, student records, generated datasets, credentials or checkpoints. Use private storage, independent review and explicit versioned publication. No automatic model training on upload.
