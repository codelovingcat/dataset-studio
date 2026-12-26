"""Print the private PostgreSQL schema for a fresh, dedicated Supabase project."""

import re
from pathlib import Path

sql = (Path(__file__).resolve().parents[1] / "studio/schema.sql").read_text(encoding="utf-8")
print("""BEGIN;
CREATE SCHEMA IF NOT EXISTS dataset_studio;
REVOKE ALL ON SCHEMA dataset_studio FROM public, anon, authenticated;
SET LOCAL search_path=dataset_studio,pg_catalog;""")
print(sql)
for table in re.findall("CREATE TABLE IF NOT EXISTS (\\w+)", sql):
    print(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
print("""REVOKE ALL ON ALL TABLES IN SCHEMA dataset_studio FROM public, anon, authenticated;
COMMIT;""")
