-- Jev gate trial: keep Jev's score (its probability of "yes") for every call, so the
-- PAM_JEV_GATE threshold can be reviewed. NULL for other models.
-- Run with: psql -d pam -f pam/migrations/006_jev_score.sql

ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS score real;
