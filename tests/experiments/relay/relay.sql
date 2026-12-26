-- Only on DATA-01's private, disposable instance. Queue DDL never touches public.
CREATE SCHEMA relay_queue;
GRANT USAGE, CREATE ON SCHEMA relay_queue TO kino_app;
ALTER TABLE data01.outbox ADD UNIQUE (store_id, event_id);
CREATE TABLE data01.delivery (
    trial text NOT NULL,
    store_id uuid NOT NULL,
    consumer text NOT NULL CHECK (consumer IN ('kitchen','ledger')),
    event_id uuid NOT NULL,
    due timestamptz NOT NULL,
    lease uuid,
    expires timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    done boolean NOT NULL DEFAULT false,
    PRIMARY KEY (trial,store_id,consumer,event_id),
    FOREIGN KEY (store_id,event_id) REFERENCES data01.outbox(store_id,event_id)
);
CREATE INDEX pending ON data01.delivery(store_id,consumer,due) WHERE NOT done;
CREATE TABLE data01.effect (
    trial text NOT NULL,
    store_id uuid NOT NULL,
    consumer text NOT NULL,
    event_id uuid NOT NULL,
    PRIMARY KEY (trial,store_id,consumer,event_id),
    FOREIGN KEY (trial,store_id,consumer,event_id) REFERENCES data01.delivery
);
ALTER TABLE data01.delivery ENABLE ROW LEVEL SECURITY;
ALTER TABLE data01.effect ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped ON data01.delivery TO kino_app
    USING (store_id = (SELECT public.current_store_id()));
CREATE POLICY scoped ON data01.effect TO kino_app
    USING (store_id = (SELECT public.current_store_id()));
GRANT SELECT,INSERT,UPDATE ON data01.delivery TO kino_app;
GRANT SELECT,INSERT ON data01.effect TO kino_app;

CREATE TABLE data01.receipt (
    store_id uuid NOT NULL,
    event_id uuid NOT NULL,
    attempts integer NOT NULL,
    status text NOT NULL,
    PRIMARY KEY (store_id, event_id),
    FOREIGN KEY (store_id, event_id) REFERENCES data01.outbox (store_id, event_id)
);
ALTER TABLE data01.receipt ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped ON data01.receipt TO kino_app
    USING (store_id = (SELECT public.current_store_id()));
GRANT SELECT,INSERT,UPDATE ON data01.receipt TO kino_app;
