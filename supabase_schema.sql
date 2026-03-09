-- Run this once in your Supabase SQL editor

-- Usage tracking table
CREATE TABLE IF NOT EXISTS usage_tracking (
  id          BIGSERIAL PRIMARY KEY,
  phone_number TEXT NOT NULL,
  month_key    TEXT NOT NULL,           -- e.g. "2026-03"
  minutes_used DECIMAL(10,2) DEFAULT 0,
  call_count   INTEGER DEFAULT 0,
  last_call_at TIMESTAMPTZ,
  created_at   TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(phone_number, month_key)
);

CREATE INDEX IF NOT EXISTS idx_usage_lookup
  ON usage_tracking(phone_number, month_key);

-- Atomic upsert function — safe for concurrent calls
CREATE OR REPLACE FUNCTION upsert_usage(
  p_phone   TEXT,
  p_month   TEXT,
  p_minutes DECIMAL
) RETURNS VOID AS $$
BEGIN
  INSERT INTO usage_tracking (phone_number, month_key, minutes_used, call_count, last_call_at)
  VALUES (p_phone, p_month, p_minutes, 1, NOW())
  ON CONFLICT (phone_number, month_key)
  DO UPDATE SET
    minutes_used = usage_tracking.minutes_used + EXCLUDED.minutes_used,
    call_count   = usage_tracking.call_count + 1,
    last_call_at = NOW();
END;
$$ LANGUAGE plpgsql;
