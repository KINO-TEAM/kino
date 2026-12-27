-- Review separately before enabling. Apply once as a non-application schema owner.
-- Omit transaction statements so the installer can roll the whole unit back.
CREATE SCHEMA kino_ops;
REVOKE ALL ON SCHEMA kino_ops FROM PUBLIC;
COMMENT ON SCHEMA kino_ops IS 'KINO optional store journal revision 1';
CREATE TABLE kino_ops.changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id),
    actor_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('ticket','balance','stock-event','sale')),
    ref jsonb NOT NULL,
    snapshot jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX changes_lookup ON kino_ops.changes(store_id, kind, id);
GRANT INSERT ON kino_ops.changes TO kino_app;
CREATE TABLE kino_ops.entries (
    store_id uuid NOT NULL REFERENCES access.stores(id),
    kind text NOT NULL,
    ref jsonb NOT NULL,
    value jsonb NOT NULL,
    due_at timestamptz,
    on_board boolean NOT NULL DEFAULT false,
    PRIMARY KEY (store_id, kind, ref)
);
CREATE INDEX open_tickets ON kino_ops.entries(store_id,kind) WHERE on_board;
CREATE INDEX entries_due ON kino_ops.entries (store_id, kind, due_at)
    WHERE due_at IS NOT NULL;

CREATE TABLE kino_ops.commands (
    store_id uuid NOT NULL REFERENCES access.stores(id),
    actor_id uuid NOT NULL,
    operation text NOT NULL,
    key_id text NOT NULL,
    request jsonb NOT NULL,
    result jsonb,
    PRIMARY KEY (store_id, actor_id, operation, key_id)
);
CREATE TABLE kino_ops.history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id),
    actor_id uuid NOT NULL,
    operation text NOT NULL,
    key_id text,
    outcome text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX history_lookup ON kino_ops.history(store_id, recorded_at);
CREATE TABLE kino_ops.signals (
    store_id uuid NOT NULL REFERENCES access.stores(id),
    signal_id uuid NOT NULL,
    topic text NOT NULL,
    entity uuid NOT NULL,
    version bigint NOT NULL CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    retired boolean NOT NULL DEFAULT false,
    PRIMARY KEY (store_id, signal_id),
    UNIQUE (store_id, topic, entity, version)
);
CREATE INDEX signals_active ON kino_ops.signals(store_id, topic, created_at) WHERE NOT retired;
CREATE TABLE kino_ops.attempts (
    store_id uuid NOT NULL,
    signal_id uuid NOT NULL,
    consumer text NOT NULL,
    token uuid NOT NULL,
    state text NOT NULL CHECK (state IN ('sending','confirmed','retry','unknown','manual')),
    attempts int NOT NULL CHECK (attempts BETWEEN 1 AND 4),
    due_at timestamptz NOT NULL,
    PRIMARY KEY (store_id, signal_id, consumer),
    FOREIGN KEY (store_id, signal_id) REFERENCES kino_ops.signals(store_id, signal_id)
);
DO $policy$
DECLARE rel text;
BEGIN
    FOREACH rel IN ARRAY ARRAY['entries','commands','history','changes','signals','attempts'] LOOP
        EXECUTE format('ALTER TABLE kino_ops.%I ENABLE ROW LEVEL SECURITY',rel);
        EXECUTE format('ALTER TABLE kino_ops.%I FORCE ROW LEVEL SECURITY',rel);
        EXECUTE format('CREATE POLICY store_boundary ON kino_ops.%I TO kino_app
            USING (store_id = (SELECT public.current_store_id()))
            WITH CHECK (store_id = (SELECT public.current_store_id()))',rel);
    END LOOP;
END
$policy$;
GRANT USAGE ON SCHEMA kino_ops TO kino_app;
GRANT SELECT,INSERT,UPDATE(value,due_at,on_board) ON kino_ops.entries TO kino_app;
GRANT SELECT,INSERT,UPDATE(result) ON kino_ops.commands TO kino_app;
GRANT INSERT ON kino_ops.history TO kino_app;
GRANT SELECT,INSERT,UPDATE(retired) ON kino_ops.signals TO kino_app;
GRANT SELECT,INSERT,UPDATE(token,state,attempts,due_at) ON kino_ops.attempts TO kino_app;
