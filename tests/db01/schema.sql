-- DB-01 only. The module fixture owns these two schemas for the duration of the tests.
CREATE SCHEMA db01_catalog;
CREATE SCHEMA db01_orders;

CREATE TABLE db01_catalog.menu_groups (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id) ON DELETE RESTRICT,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    description text CHECK (char_length(description) <= 200),
    sort_order integer NOT NULL CHECK (sort_order >= 0),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (store_id, id)
);
CREATE INDEX ON db01_catalog.menu_groups (store_id, sort_order, created_at);

CREATE TABLE db01_catalog.menu_items (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id) ON DELETE RESTRICT,
    menu_group_id uuid,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    description text CHECK (char_length(description) <= 200),
    price_amount bigint NOT NULL CHECK (price_amount >= 0),
    sale_status text NOT NULL CHECK (sale_status IN ('on_sale', 'sold_out')),
    sort_order integer NOT NULL CHECK (sort_order >= 0),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (store_id, id),
    FOREIGN KEY (store_id, menu_group_id)
        REFERENCES db01_catalog.menu_groups(store_id, id) ON DELETE RESTRICT
);
CREATE INDEX ON db01_catalog.menu_items (store_id, sort_order, created_at);
CREATE INDEX ON db01_catalog.menu_items (store_id, menu_group_id);

CREATE TABLE db01_catalog.option_groups (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id) ON DELETE RESTRICT,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    min_select integer NOT NULL CHECK (min_select >= 0),
    max_select integer NOT NULL CHECK (max_select >= 1 AND max_select >= min_select),
    price_rule text NOT NULL DEFAULT 'sum' CHECK (price_rule IN ('sum', 'max')),
    sort_order integer NOT NULL CHECK (sort_order >= 0),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (store_id, id)
);
CREATE INDEX ON db01_catalog.option_groups (store_id, sort_order, created_at);

CREATE TABLE db01_catalog.options (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    option_group_id uuid NOT NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    price_delta_amount bigint NOT NULL CHECK (price_delta_amount >= 0),
    sale_status text NOT NULL CHECK (sale_status IN ('on_sale', 'sold_out')),
    max_quantity integer NOT NULL DEFAULT 1 CHECK (max_quantity BETWEEN 1 AND 10),
    sort_order integer NOT NULL CHECK (sort_order >= 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (store_id, id),
    UNIQUE (option_group_id, sort_order),
    FOREIGN KEY (store_id, option_group_id)
        REFERENCES db01_catalog.option_groups(store_id, id) ON DELETE CASCADE
);

CREATE TABLE db01_catalog.menu_item_option_groups (
    store_id uuid NOT NULL,
    menu_item_id uuid NOT NULL,
    option_group_id uuid NOT NULL,
    sort_order integer NOT NULL CHECK (sort_order >= 0),
    PRIMARY KEY (store_id, menu_item_id, option_group_id),
    UNIQUE (store_id, menu_item_id, sort_order),
    FOREIGN KEY (store_id, menu_item_id)
        REFERENCES db01_catalog.menu_items(store_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (store_id, option_group_id)
        REFERENCES db01_catalog.option_groups(store_id, id) ON DELETE RESTRICT
);
CREATE INDEX ON db01_catalog.menu_item_option_groups (store_id, option_group_id);

CREATE TABLE db01_orders.orders (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES access.stores(id) ON DELETE RESTRICT,
    status text NOT NULL CHECK (status IN ('accepted')),
    channel text NOT NULL CHECK (channel IN ('pos','baemin','coupang_eats','yogiyo','ddangyo')),
    order_no integer NOT NULL CHECK (order_no >= 1),
    fulfillment_type text NOT NULL CHECK (fulfillment_type IN ('delivery','takeout','dine_in')),
    table_label text CHECK (table_label IS NULL OR
        (fulfillment_type = 'dine_in' AND char_length(table_label) BETWEEN 1 AND 10)),
    customer_id uuid,
    items_total_amount bigint NOT NULL CHECK (items_total_amount >= 0),
    total_amount bigint NOT NULL CHECK (total_amount >= 0),
    payment_method text CHECK (payment_method IN ('card','cash','transfer','platform_prepaid','other')),
    payment_status text NOT NULL CHECK (payment_status IN ('paid','unpaid')),
    paid_at timestamptz,
    store_request text CHECK (char_length(store_request) <= 500),
    rider_request text CHECK (rider_request IS NULL OR
        (fulfillment_type = 'delivery' AND char_length(rider_request) <= 500)),
    -- POS supplies its validated default. A missing platform value remains unknown.
    utensils_needed boolean CHECK (channel <> 'pos' OR utensils_needed IS NOT NULL),
    memo text CHECK (char_length(memo) <= 200),
    ordered_at timestamptz NOT NULL,
    business_date date NOT NULL,
    created_by_type text NOT NULL CHECK (created_by_type IN ('user','ai','system')),
    created_by_id uuid NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (store_id, id),
    CONSTRAINT order_number_per_day UNIQUE (store_id, business_date, order_no)
);
CREATE INDEX ledger_by_day ON db01_orders.orders (store_id, business_date, ordered_at DESC, id DESC);
CREATE INDEX unpaid_by_day ON db01_orders.orders (store_id, business_date) WHERE payment_status='unpaid';

CREATE TABLE db01_orders.order_items (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    line_no integer NOT NULL CHECK (line_no >= 1),
    menu_item_id uuid,
    name text NOT NULL,
    base_price_amount bigint NOT NULL CONSTRAINT line_base_price CHECK (base_price_amount >= 0),
    unit_price_amount bigint NOT NULL CHECK (unit_price_amount >= base_price_amount),
    quantity integer NOT NULL CONSTRAINT line_quantity CHECK (quantity BETWEEN 1 AND 99),
    line_total_amount bigint NOT NULL CONSTRAINT line_total CHECK (line_total_amount = unit_price_amount * quantity),
    UNIQUE (store_id, id),
    UNIQUE (order_id, line_no),
    FOREIGN KEY (store_id, order_id)
        REFERENCES db01_orders.orders(store_id, id) ON DELETE RESTRICT
);
CREATE INDEX ON db01_orders.order_items (store_id, menu_item_id);

CREATE TABLE db01_orders.order_item_options (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    order_item_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 1),
    option_group_id uuid,
    option_group_name text NOT NULL,
    price_rule text NOT NULL CHECK (price_rule IN ('sum','max')),
    option_id uuid,
    name text NOT NULL,
    price_delta_amount bigint NOT NULL CHECK (price_delta_amount >= 0),
    quantity integer NOT NULL CHECK (quantity >= 1),
    UNIQUE (store_id, id),
    UNIQUE (order_item_id, position),
    UNIQUE (order_item_id, option_id),
    FOREIGN KEY (store_id, order_item_id)
        REFERENCES db01_orders.order_items(store_id, id) ON DELETE RESTRICT
);

CREATE TABLE db01_orders.order_adjustments (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 1),
    kind text NOT NULL CHECK (kind IN ('discount','delivery_fee','packaging_fee','other_fee')),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    amount bigint NOT NULL CHECK (amount >= 0),
    UNIQUE (store_id, id),
    UNIQUE (order_id, position),
    FOREIGN KEY (store_id, order_id)
        REFERENCES db01_orders.orders(store_id, id) ON DELETE RESTRICT
);

CREATE TABLE db01_orders.order_contacts (
    order_id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    customer_name text,
    phone text,
    address text,
    address_detail text,
    created_at timestamptz NOT NULL,
    FOREIGN KEY (store_id, order_id)
        REFERENCES db01_orders.orders(store_id, id) ON DELETE RESTRICT
);

-- ADR-005 and ADR-008. Apply only to the tables created above.
DO $draft$
DECLARE
    target regclass;
    stamp text;
BEGIN
    FOR target IN SELECT oid::regclass FROM pg_class
        WHERE relkind = 'r' AND relnamespace IN ('db01_catalog'::regnamespace, 'db01_orders'::regnamespace)
    LOOP
        FOR stamp IN SELECT attname FROM pg_attribute
            WHERE attrelid = target AND atttypid = 'timestamptz'::regtype AND NOT attisdropped
        LOOP
            EXECUTE 'ALTER TABLE ' || target || ' ADD COLUMN ' || quote_ident(stamp || '_kst')
                || ' timestamp GENERATED ALWAYS AS (' || quote_ident(stamp)
                || ' AT TIME ZONE ''Asia/Seoul'') STORED';
        END LOOP;
        EXECUTE 'ALTER TABLE ' || target || ' ENABLE ROW LEVEL SECURITY';
        EXECUTE 'CREATE POLICY store_isolation ON ' || target || ' TO kino_app'
            || ' USING (store_id = (SELECT public.current_store_id()))'
            || ' WITH CHECK (store_id = (SELECT public.current_store_id()))';
    END LOOP;
END
$draft$;

GRANT USAGE ON SCHEMA db01_catalog, db01_orders TO kino_app;
-- Only the tables exercised by DB-01. Contact access remains undecided (D09).
GRANT SELECT, INSERT ON db01_catalog.menu_groups, db01_catalog.menu_items,
    db01_catalog.option_groups, db01_catalog.options, db01_catalog.menu_item_option_groups,
    db01_orders.orders, db01_orders.order_items TO kino_app;
GRANT UPDATE (menu_group_id) ON db01_catalog.menu_items TO kino_app;
GRANT UPDATE (version) ON db01_orders.orders TO kino_app;
