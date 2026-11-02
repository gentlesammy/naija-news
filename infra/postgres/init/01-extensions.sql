-- Runs once, when the Postgres data volume is first created.
-- pg_trgm: fuzzy matching and story clustering. unaccent: "Oyo" matches "Ọ̀yọ́" in search.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
