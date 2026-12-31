-- Per-submission, explicitly supplied names; no guest identity backfill.
ALTER TABLE engagement_participant_responses ADD COLUMN IF NOT EXISTS submitted_name varchar(100);
ALTER TABLE engagement_qna_questions ADD COLUMN IF NOT EXISTS submitted_name varchar(100);
