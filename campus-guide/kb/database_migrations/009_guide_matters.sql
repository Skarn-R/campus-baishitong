CREATE TABLE guide_matters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL,
    aliases TEXT NOT NULL,
    steps TEXT NOT NULL,
    question_goal TEXT NOT NULL,
    search_keywords TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft','published','disabled')),
    sort_order INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT
);
