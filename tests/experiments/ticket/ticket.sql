CREATE SCHEMA ticket_test;
CREATE TABLE ticket_test.board (
    store uuid NOT NULL, oid uuid NOT NULL, pizzas integer NOT NULL CHECK (pizzas >= 0),
    revision integer NOT NULL DEFAULT 1,
    generation integer NOT NULL DEFAULT 0,
    review boolean NOT NULL DEFAULT false,
    retired boolean NOT NULL DEFAULT false,
    snapshot jsonb,
    PRIMARY KEY(store,oid)
);
CREATE TABLE ticket_test.ready (
    store uuid NOT NULL, oid uuid NOT NULL,
    round_no integer NOT NULL CHECK (round_no=1),
    kind text NOT NULL CHECK (kind='ready'),
    destination text NOT NULL,
    PRIMARY KEY(store,oid,round_no,kind),
    FOREIGN KEY(store,oid) REFERENCES ticket_test.board
);
CREATE TABLE ticket_test.extension (
    store uuid NOT NULL, oid uuid NOT NULL, request_key text NOT NULL,
    inputs jsonb NOT NULL, result jsonb NOT NULL,
    PRIMARY KEY(store,request_key),
    FOREIGN KEY(store,oid) REFERENCES ticket_test.board
);
GRANT USAGE ON SCHEMA ticket_test TO kino_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA ticket_test TO kino_app;
GRANT UPDATE ON ticket_test.board TO kino_app;
ALTER TABLE ticket_test.board ENABLE ROW LEVEL SECURITY;
ALTER TABLE ticket_test.ready ENABLE ROW LEVEL SECURITY;
ALTER TABLE ticket_test.extension ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped ON ticket_test.board TO kino_app
    USING (store = nullif(current_setting('kino.store_id',true),'')::uuid);
CREATE POLICY scoped ON ticket_test.ready TO kino_app
    USING (store = nullif(current_setting('kino.store_id',true),'')::uuid);
CREATE POLICY scoped ON ticket_test.extension TO kino_app
    USING (store = nullif(current_setting('kino.store_id',true),'')::uuid);
