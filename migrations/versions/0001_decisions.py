"""Decisions, their features, labels, answers to repeats, and the audit log.

The queries that these tables serve:

- api: the answer to one payment ID                         idempotency_keys, primary key
- storage: insert, and does this payment have a decision?   primary keys
- analysts, in a later step: the newest decisions first      decisions_newest
- a payment's labels                                        labels_of_payment

Times are milliseconds since 1970 as Kafka has them, so that a decision replays exactly (DEC-7).
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE decisions (
    payment_id        text PRIMARY KEY CHECK (payment_id ~ '^pay_[a-z2-7]{16}$'),
    request_id        text NOT NULL CHECK (request_id ~ '^[0-9a-f]{32}$'),
    at_ms             bigint NOT NULL CHECK (at_ms >= 0),
    amount_paise      bigint NOT NULL CHECK (amount_paise BETWEEN 1 AND 100000000),
    card_id           text NOT NULL CHECK (card_id ~ '^crd_[a-z2-7]{16}$'),
    device_id         text NOT NULL CHECK (device_id ~ '^dev_[a-z2-7]{16}$'),
    merchant_id       text NOT NULL CHECK (merchant_id ~ '^mer_[a-z2-7]{16}$'),
    address_id        text NOT NULL CHECK (address_id ~ '^net_[a-z2-7]{16}$'),
    category          text NOT NULL,
    channel           text NOT NULL,
    card_age_days     integer NOT NULL CHECK (card_age_days >= 0),
    shipping_matches  boolean NOT NULL,
    city_tier         smallint NOT NULL CHECK (city_tier BETWEEN 1 AND 3),
    age_band          text NOT NULL,
    client_time_ms    bigint,
    action            text NOT NULL CHECK (action IN ('approve', 'review', 'block')),
    if_unanswered     text NOT NULL CHECK (if_unanswered IN ('approve', 'block')),
    answer_by_ms      bigint,
    decided_by        text NOT NULL,
    fallbacks         text[] NOT NULL,
    model_p           double precision CHECK (model_p BETWEEN 0 AND 1),
    p                 double precision CHECK (p BETWEEN 0 AND 1),
    cost_approve_paise bigint CHECK (cost_approve_paise >= 0),
    cost_block_paise  bigint CHECK (cost_block_paise >= 0),
    cost_review_paise bigint CHECK (cost_review_paise >= 0),
    slot_price_paise  bigint CHECK (slot_price_paise >= 0),
    slots_taken       integer NOT NULL CHECK (slots_taken >= 0),
    day_ms            integer NOT NULL CHECK (day_ms BETWEEN 0 AND 86399999),
    refusals          integer NOT NULL CHECK (refusals >= 0),
    chance            double precision CHECK (chance BETWEEN 0 AND 1),
    policy_version    text NOT NULL,
    model_version     text NOT NULL,
    bundle            text,
    in_windows        boolean NOT NULL,
    reasons           text[] NOT NULL,
    stored_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nulls(model_p, p, cost_approve_paise, cost_block_paise, cost_review_paise)
           IN (0, 5)),
    CHECK ((action = 'review') = (answer_by_ms IS NOT NULL))
);
CREATE INDEX decisions_newest ON decisions (at_ms DESC);

CREATE TABLE decision_features (
    payment_id  text PRIMARY KEY REFERENCES decisions,
    features    jsonb NOT NULL CHECK (jsonb_typeof(features) = 'object')
);

-- Small, so that finding an old answer stays quick. `api` can read nothing else.
CREATE TABLE idempotency_keys (
    payment_id    text PRIMARY KEY REFERENCES decisions,
    content_hash  text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{16,64}$'),
    action        text NOT NULL CHECK (action IN ('approve', 'review', 'block'))
);

-- No link to decisions: a label has its own topic, so it can arrive before its decision.
CREATE TABLE labels (
    label_id        text PRIMARY KEY CHECK (label_id ~ '^lbl_[a-z2-7]{16}$'),
    payment_id      text NOT NULL CHECK (payment_id ~ '^pay_[a-z2-7]{16}$'),
    card_id         text NOT NULL CHECK (card_id ~ '^crd_[a-z2-7]{16}$'),
    value           text NOT NULL CHECK (value IN ('genuine', 'fraud')),
    source          text NOT NULL CHECK (source IN ('customer', 'analyst')),
    given_by        text NOT NULL CHECK (given_by ~ '^[a-z][a-z0-9_-]{2,39}$'),
    happened_at_ms  bigint NOT NULL CHECK (happened_at_ms >= 0),
    known_at_ms     bigint NOT NULL,
    stored_at       timestamptz NOT NULL DEFAULT now(),
    CHECK (known_at_ms >= happened_at_ms)
);
CREATE INDEX labels_of_payment ON labels (payment_id, known_at_ms);

CREATE TABLE audit_log (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at       timestamptz NOT NULL DEFAULT now(),
    db_role  text NOT NULL DEFAULT session_user,
    actor    text NOT NULL CHECK (length(actor) BETWEEN 1 AND 60),
    action   text NOT NULL CHECK (action ~ '^[a-z_]{3,40}$'),
    details  jsonb NOT NULL DEFAULT '{}' CHECK (length(details::text) <= 4000)
);
"""

# Rights already forbid a change. The trigger also stops the owner of the table (SEC-33).
APPEND_ONLY = """
CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION 'the audit log can only grow' USING ERRCODE = 'insufficient_privilege';
END $$;
REVOKE ALL ON FUNCTION refuse_change() FROM PUBLIC;
CREATE TRIGGER audit_log_only_grows BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();
"""

# storage adds rows and changes none. It sees only what tells a repeat from a second decision.
RIGHTS = """
GRANT SELECT (payment_id, content_hash, action) ON idempotency_keys TO api;
GRANT INSERT ON decisions, decision_features, idempotency_keys, labels TO storage;
GRANT SELECT (payment_id, request_id) ON decisions TO storage;
GRANT INSERT (actor, action, details) ON audit_log TO storage;
"""


def upgrade() -> None:
    for statements in (TABLES, APPEND_ONLY, RIGHTS):
        op.execute(statements)


def downgrade() -> None:
    raise NotImplementedError("the record is never dropped. Write a new migration instead")
