CREATE EXTENSION IF NOT EXISTS vector;

-- ---------- corpus ----------
CREATE TABLE sources (
  id              TEXT PRIMARY KEY,                       -- e.g. 'hdfc-midcap-page'
  url             TEXT NOT NULL UNIQUE,                   -- live official URL (what gets cited)
  title           TEXT NOT NULL,
  publisher       TEXT NOT NULL CHECK (publisher IN ('AMC','AMFI','SEBI','GROWW')),
  kind            TEXT NOT NULL CHECK (kind IN ('corpus','educational')),
  scheme          TEXT,                                   -- NULL for multi-scheme or general docs
  format          TEXT NOT NULL CHECK (format IN ('html','html_snapshot','pdf','pdf_snapshot','nav_txt')),
  refresh_mode    TEXT NOT NULL CHECK (refresh_mode IN ('auto','manual')),          -- R15
  volatility      TEXT NOT NULL CHECK (volatility IN ('stable','volatile','mixed')), -- R14
  m1_status       TEXT NOT NULL CHECK (m1_status IN ('confirmed','to_confirm')),    -- research §1.1
  snapshot_path   TEXT,                                   -- latest raw copy under data/snapshots/
  content_hash    TEXT,                                   -- hash of the boilerplate-filtered extract
  last_checked_at TIMESTAMPTZ,
  status          TEXT NOT NULL DEFAULT 'active'          -- active | fetch_failed
);
CREATE TABLE chunks (
  id             TEXT PRIMARY KEY,                        -- '<source_id>:<section-slug>:<n>:<sha8>' (R13)
  source_id      TEXT NOT NULL REFERENCES sources(id),
  section        TEXT,
  page           INT,                                     -- PDFs: cited as url#page=N
  context_header TEXT,                                    -- [Document | Scheme | Section | Page]; embedded, not displayed
  text           TEXT NOT NULL,                           -- clean text shown in the Sources panel
  content_hash   TEXT NOT NULL,                           -- full SHA-256 of text
  scheme         TEXT,                                    -- canonical AMFI scheme name
  topic          TEXT,
  volatile       BOOLEAN NOT NULL DEFAULT FALSE,          -- NAV / TER / AUM chunks (R14)
  as_of          DATE,                                    -- date printed in the source, or NAV date
  embedding      vector(384) NOT NULL,
  tsv            tsvector GENERATED ALWAYS AS
                   (to_tsvector('english', coalesce(context_header, '') || ' ' || text)) STORED,
  active         BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);

-- ---------- weekly loop ----------
CREATE TABLE review_uploads (
  id BIGSERIAL PRIMARY KEY, filename TEXT, uploaded_by TEXT, uploaded_at TIMESTAMPTZ DEFAULT now(),
  rows_total INT, rows_kept INT, rows_dropped_pii INT, rows_duplicate INT
);
CREATE TABLE reviews (
  id                 BIGSERIAL PRIMARY KEY,
  upload_id          BIGINT REFERENCES review_uploads(id),
  external_review_id TEXT NOT NULL UNIQUE,
  review_date        DATE NOT NULL,
  rating             SMALLINT,
  text               TEXT NOT NULL,                       -- RedactedTextType
  had_pii            BOOLEAN NOT NULL DEFAULT FALSE,
  embedding          vector(384)
);
CREATE INDEX reviews_date_idx ON reviews (review_date);

CREATE TABLE weekly_runs (
  id BIGSERIAL PRIMARY KEY,
  iso_year INT NOT NULL, iso_week INT NOT NULL, revision INT NOT NULL DEFAULT 1,
  status TEXT NOT NULL,             -- scheduled|ingesting|clustering|generating|validating|awaiting_approval|completed|failed|needs_attention
  step TEXT, attention_reason TEXT, stats JSONB NOT NULL DEFAULT '{}',
  started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
  UNIQUE (iso_year, iso_week, revision)
);
CREATE TABLE themes (
  id BIGSERIAL PRIMARY KEY, weekly_run_id BIGINT NOT NULL REFERENCES weekly_runs(id),
  label TEXT NOT NULL, description TEXT, review_count INT NOT NULL,
  rank INT NOT NULL, is_top3 BOOLEAN NOT NULL, centroid vector(384)
);
CREATE TABLE theme_reviews (
  theme_id BIGINT REFERENCES themes(id), review_id BIGINT REFERENCES reviews(id),
  distance REAL, PRIMARY KEY (theme_id, review_id)
);
CREATE TABLE confusions (
  id BIGSERIAL PRIMARY KEY, weekly_run_id BIGINT NOT NULL REFERENCES weekly_runs(id),
  theme_id BIGINT REFERENCES themes(id), statement TEXT NOT NULL,
  evidence_review_ids BIGINT[] NOT NULL
);
CREATE TABLE pulses (
  id BIGSERIAL PRIMARY KEY, weekly_run_id BIGINT NOT NULL UNIQUE REFERENCES weekly_runs(id),
  body TEXT NOT NULL, word_count INT NOT NULL, actions JSONB NOT NULL, status TEXT NOT NULL
);
CREATE TABLE pulse_quotes (
  pulse_id BIGINT REFERENCES pulses(id), review_id BIGINT REFERENCES reviews(id),
  position SMALLINT, PRIMARY KEY (pulse_id, review_id)
);
CREATE TABLE explainers (
  id BIGSERIAL PRIMARY KEY, code TEXT UNIQUE,              -- 'CE-2026-W49-01'
  weekly_run_id BIGINT REFERENCES weekly_runs(id), confusion_id BIGINT REFERENCES confusions(id),
  title TEXT NOT NULL, bullets JSONB NOT NULL,             -- [{text, chunk_id, source_id}]
  links TEXT[] NOT NULL,
  status TEXT NOT NULL,                                    -- draft|pending_approval|published|rejected|superseded|retired
  published_at TIMESTAMPTZ, retired_reason TEXT
);
CREATE TABLE canonical_chunks (
  id BIGSERIAL PRIMARY KEY, explainer_id BIGINT NOT NULL REFERENCES explainers(id),
  bullet_idx SMALLINT NOT NULL, text TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES sources(id),
  chunk_id TEXT REFERENCES chunks(id), embedding vector(384) NOT NULL
);

-- ---------- response loop ----------
CREATE TABLE question_clusters (
  id BIGSERIAL PRIMARY KEY, canonical_text TEXT NOT NULL, topic TEXT NOT NULL, scheme TEXT,
  embedding vector(384) NOT NULL, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE questions (
  id BIGSERIAL PRIMARY KEY,
  text TEXT NOT NULL,                                      -- RedactedTextType
  pii_redacted BOOLEAN NOT NULL DEFAULT FALSE, pii_types TEXT[] NOT NULL DEFAULT '{}',
  received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  iso_year INT NOT NULL, iso_week INT NOT NULL,            -- computed in IST at insert
  intent TEXT, topic TEXT, scheme TEXT,
  cluster_id BIGINT REFERENCES question_clusters(id),
  status TEXT NOT NULL DEFAULT 'queued'                    -- queued|processing|drafted|error
);
CREATE VIEW question_weekly_counts AS
  SELECT cluster_id, iso_year, iso_week, COUNT(*) AS n
  FROM questions WHERE cluster_id IS NOT NULL
  GROUP BY cluster_id, iso_year, iso_week;
CREATE TABLE pulse_repeated_questions (
  pulse_id BIGINT REFERENCES pulses(id), cluster_id BIGINT REFERENCES question_clusters(id),
  count INT NOT NULL, PRIMARY KEY (pulse_id, cluster_id)
);
CREATE TABLE drafts (
  id BIGSERIAL PRIMARY KEY, question_id BIGINT NOT NULL UNIQUE REFERENCES questions(id),
  route TEXT NOT NULL, body TEXT NOT NULL, citation_url TEXT NOT NULL, footer TEXT NOT NULL,
  routing_note TEXT NOT NULL, explainer_id BIGINT REFERENCES explainers(id),
  docs_searched TEXT[], status TEXT NOT NULL,              -- ready|flagged|approved|rejected
  decided_by TEXT, decided_at TIMESTAMPTZ, reject_reason TEXT,
  version INT NOT NULL DEFAULT 1
);
CREATE TABLE draft_versions (
  id BIGSERIAL PRIMARY KEY, draft_id BIGINT NOT NULL REFERENCES drafts(id),
  version INT NOT NULL, body TEXT NOT NULL, edited_by TEXT, edited_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (draft_id, version)
);
CREATE TABLE claims (
  id BIGSERIAL PRIMARY KEY,
  draft_id BIGINT REFERENCES drafts(id), explainer_id BIGINT REFERENCES explainers(id),
  text TEXT NOT NULL, chunk_id TEXT NOT NULL REFERENCES chunks(id),
  CHECK ((draft_id IS NULL) <> (explainer_id IS NULL))
);
CREATE TABLE reviewer_flags (
  id BIGSERIAL PRIMARY KEY, draft_id BIGINT NOT NULL REFERENCES drafts(id),
  code TEXT NOT NULL, message TEXT NOT NULL, layer TEXT NOT NULL CHECK (layer IN ('validator','llm','guard','privacy'))
);
CREATE TABLE explainer_usages (
  explainer_id BIGINT REFERENCES explainers(id), question_id BIGINT REFERENCES questions(id),
  similarity REAL NOT NULL, at TIMESTAMPTZ DEFAULT now(), PRIMARY KEY (explainer_id, question_id)
);

-- ---------- approvals ----------
CREATE TABLE pending_actions (
  id BIGSERIAL PRIMARY KEY, weekly_run_id BIGINT REFERENCES weekly_runs(id),
  type TEXT NOT NULL CHECK (type IN ('GDOC_APPEND_PULSE','GDOC_APPEND_EXPLAINER','GMAIL_DRAFT_PULSE','PUBLISH_CANONICAL_EXPLAINER')),
  subject_id BIGINT,                                       -- pulse_id or explainer_id
  target JSONB NOT NULL, payload JSONB NOT NULL, payload_hash TEXT NOT NULL,
  status TEXT NOT NULL,          -- awaiting_approval|approved|executing|executed|failed|needs_verification|rejected|expired
  approved_by TEXT, approved_at TIMESTAMPTZ, approved_hash TEXT,
  executed_at TIMESTAMPTZ, external_ref TEXT, error TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- ---------- ops ----------
CREATE TABLE jobs (
  id BIGSERIAL PRIMARY KEY, kind TEXT NOT NULL, payload JSONB NOT NULL,  -- payload holds IDs only
  status TEXT NOT NULL DEFAULT 'queued', priority INT NOT NULL DEFAULT 0,
  attempts INT NOT NULL DEFAULT 0, max_attempts INT NOT NULL DEFAULT 3,
  run_after TIMESTAMPTZ NOT NULL DEFAULT now(), locked_by TEXT, locked_at TIMESTAMPTZ,
  last_error TEXT, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX jobs_claim_idx ON jobs (status, run_after, priority DESC);
CREATE TABLE agent_traces (
  id BIGSERIAL PRIMARY KEY, subject_type TEXT NOT NULL, subject_id BIGINT NOT NULL,
  agent TEXT NOT NULL, step INT NOT NULL, tool TEXT, tool_args JSONB, result_summary JSONB,
  latency_ms INT, tokens_in INT, tokens_out INT, cache_read_tokens INT, request_id TEXT,
  at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE audit_log (
  id BIGSERIAL PRIMARY KEY, actor TEXT NOT NULL, entity TEXT NOT NULL, entity_id BIGINT NOT NULL,
  action TEXT NOT NULL, from_status TEXT, to_status TEXT, meta JSONB, at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE mcp_mock_calls (
  id BIGSERIAL PRIMARY KEY, action_id BIGINT, server TEXT, tool TEXT, args JSONB, at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE eval_runs (
  id BIGSERIAL PRIMARY KEY, suite TEXT NOT NULL, started_at TIMESTAMPTZ DEFAULT now(),
  passed INT, failed INT, report JSONB
);
