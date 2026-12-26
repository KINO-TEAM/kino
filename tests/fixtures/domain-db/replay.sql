-- DATA-01 only. Refuse to adopt a pre-existing schema.
CREATE SCHEMA data01;
CREATE TABLE data01.revisions (
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    request_key uuid NOT NULL,
    UNIQUE (store_id, actor_id, request_key),
    revision integer NOT NULL CHECK (revision >= 2),
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_amount bigint NOT NULL CHECK (unit_amount >= 0),
    total bigint GENERATED ALWAYS AS (quantity * unit_amount) STORED,
    PRIMARY KEY (store_id, order_id, revision),
    FOREIGN KEY (store_id, order_id) REFERENCES orders.orders (store_id, id)
);

CREATE TABLE data01.entries (
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    request_key uuid NOT NULL,
    UNIQUE (store_id, actor_id, request_key),
    -- Version 1 lives in orders.orders. Later versions must also have a matching edit.
    revision integer NOT NULL CHECK (revision >= 1),
    edited_revision integer GENERATED ALWAYS AS (NULLIF(revision, 1)) STORED,
    entry_id uuid NOT NULL DEFAULT gen_random_uuid(),
    amount bigint NOT NULL CHECK (amount > 0),
    PRIMARY KEY (store_id, order_id, entry_id),
    FOREIGN KEY (store_id, order_id) REFERENCES orders.orders (store_id, id),
    FOREIGN KEY (store_id, order_id, edited_revision)
        REFERENCES data01.revisions(store_id, order_id, revision)
);

-- Only revised events are modeled here. The original placed event stays in shared.
CREATE TABLE data01.outbox (
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    revision integer NOT NULL,
    event_id uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    UNIQUE (store_id, order_id, revision),
    FOREIGN KEY (store_id, order_id, revision)
        REFERENCES data01.revisions(store_id, order_id, revision)
);

GRANT USAGE ON SCHEMA data01 TO kino_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA data01 TO kino_app;

ALTER TABLE data01.revisions ENABLE ROW LEVEL SECURITY;
CREATE POLICY only_store ON data01.revisions TO kino_app
    USING (store_id = (SELECT public.current_store_id()))
    WITH CHECK (store_id = (SELECT public.current_store_id()));

ALTER TABLE data01.entries ENABLE ROW LEVEL SECURITY;
CREATE POLICY only_store ON data01.entries TO kino_app
    USING (store_id = (SELECT public.current_store_id()))
    WITH CHECK (store_id = (SELECT public.current_store_id()));

ALTER TABLE data01.outbox ENABLE ROW LEVEL SECURITY;
CREATE POLICY only_store ON data01.outbox TO kino_app
    USING (store_id = (SELECT public.current_store_id()))
    WITH CHECK (store_id = (SELECT public.current_store_id()));
