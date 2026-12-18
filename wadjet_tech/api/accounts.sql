CREATE TABLE IF NOT EXISTS mc_users (
 id bigserial PRIMARY KEY,username text UNIQUE NOT NULL,pwhash text NOT NULL,
 admin boolean NOT NULL DEFAULT false,phone text UNIQUE,approved boolean NOT NULL DEFAULT false,
 paid boolean NOT NULL DEFAULT false,receipt text NOT NULL DEFAULT '',
 key_data bytea,key_hint text,plan text NOT NULL DEFAULT 'free',
 credits integer NOT NULL DEFAULT 3 CHECK(credits>=0),seconds integer NOT NULL DEFAULT 10 CHECK(seconds BETWEEN 1 AND 3600),
 revision integer NOT NULL DEFAULT 0,disabled boolean NOT NULL DEFAULT false,
 visit timestamptz,zone text
);
CREATE UNIQUE INDEX IF NOT EXISTS mc_owner ON mc_users(admin) WHERE admin;
CREATE TABLE IF NOT EXISTS mc_sessions(
 token text PRIMARY KEY,uid bigint NOT NULL REFERENCES mc_users(id) ON DELETE CASCADE,
 expires timestamptz NOT NULL DEFAULT now()+interval '12 hours'
);
CREATE TABLE IF NOT EXISTS mc_calls(
 id text PRIMARY KEY,uid bigint NOT NULL REFERENCES mc_users(id),provider text NOT NULL,remote text,
 seconds integer,status text NOT NULL DEFAULT 'submitting',created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mc_calls_uid ON mc_calls(uid,created DESC);
CREATE TABLE IF NOT EXISTS mc_audit(
 paid boolean NOT NULL,receipt text NOT NULL,actor bigint NOT NULL,target bigint NOT NULL,action text NOT NULL,credits integer NOT NULL,seconds integer NOT NULL,
 plan text NOT NULL,approved boolean NOT NULL,disabled boolean NOT NULL,created timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE mc_sessions ADD COLUMN IF NOT EXISTS started timestamptz DEFAULT now();
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS locked boolean NOT NULL DEFAULT false;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS pending_email text;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS verification text;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS verify_until timestamptz;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS attempts integer NOT NULL DEFAULT 0;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS email_alert boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS verified_address ON mc_users(lower(email));
CREATE TABLE IF NOT EXISTS wadjet_notices(
 id bigserial PRIMARY KEY, uid bigint NOT NULL REFERENCES mc_users(id) ON DELETE CASCADE,
 message text NOT NULL, created timestamptz NOT NULL DEFAULT now(),
 delivery text NOT NULL DEFAULT 'dashboard', due timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS notices_by_user ON wadjet_notices(uid,created DESC);
CREATE INDEX IF NOT EXISTS due_notices ON wadjet_notices(due) WHERE delivery='pending';
CREATE TABLE IF NOT EXISTS wadjet_email_requests(
 uid bigint NOT NULL REFERENCES mc_users(id) ON DELETE CASCADE,
 destination text NOT NULL,created timestamptz NOT NULL DEFAULT now()
);

-- An explicit quota decision supersedes refunds already in flight.
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS allowance_version bigint NOT NULL DEFAULT 0;

-- Store routing outcomes only. Call text and AI chat history stay out of this table.
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS purpose text NOT NULL DEFAULT 'reminder';
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS fallback_from text;
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS route_mode text NOT NULL DEFAULT 'auto';

-- Legacy grants are inert. Keep these columns for rollback.
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS allowed_caller bigint REFERENCES mc_users(id);
ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS allowed_until timestamptz;
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS recipient_call boolean NOT NULL DEFAULT false;

ALTER TABLE mc_users ADD COLUMN IF NOT EXISTS block_direct boolean NOT NULL DEFAULT false;
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS destination_tag text;
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS destination_last4 text;
CREATE INDEX IF NOT EXISTS mc_direct_recent ON mc_calls(created DESC) WHERE recipient_call;
CREATE INDEX IF NOT EXISTS mc_destination_recent ON mc_calls(destination_tag,created DESC)
 WHERE destination_tag IS NOT NULL;
ALTER TABLE mc_calls ADD COLUMN IF NOT EXISTS trial_rejection boolean NOT NULL DEFAULT false;
