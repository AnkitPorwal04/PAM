-- Web alerts (PAM_WEB_ALERTS): every "does this already exist on the web?" check the agent ran.
-- The web page itself is not stored, only its title and link, and only for the match it picked.

CREATE TABLE IF NOT EXISTS web_suggestions (
    id          bigserial PRIMARY KEY,
    event_id    bigint      NOT NULL REFERENCES events(id) ON DELETE CASCADE,  -- what you were doing
    query       text,                                  -- the generic words sent to SearXNG (NULL = no search)
    url         text,                                  -- the result the judge picked
    title       text,
    score       real,
    reason      text,                                  -- shown to you
    decision    text        NOT NULL CHECK (decision IN ('notify', 'drop')),
    why         text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS web_suggestions_created_at ON web_suggestions (created_at);
