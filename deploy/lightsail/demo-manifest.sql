BEGIN READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL row_security = off; -- Fail rather than silently compare RLS-filtered rows.
-- Run in UTC with read access to both synthetic stores. No customer or token output.
-- Only the two original demo users are in scope. The Cognito membership is local to AWS.
WITH stores(id) AS (
    VALUES ('00000000-0000-0000-0000-000000000001'::uuid),
           ('00000000-0000-0000-0000-000000000002'::uuid)
), users(id) AS (
    VALUES ('00000000-0000-0000-0000-000000000003'::uuid),
           ('00000000-0000-0000-0000-000000000004'::uuid)
), snapshots(name, rows) AS (
    SELECT 'access.stores', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM access.stores x WHERE id IN (TABLE stores)
    UNION ALL
    SELECT 'access.users', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM access.users x WHERE id IN (TABLE users)
    UNION ALL
    SELECT 'access.memberships', jsonb_agg(to_jsonb(x) ORDER BY store_id, user_id)
    FROM access.memberships x WHERE store_id IN (TABLE stores) AND user_id IN (TABLE users)
    UNION ALL
    SELECT 'catalog.menu_groups', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM catalog.menu_groups x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'catalog.menu_items', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM catalog.menu_items x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'catalog.option_groups', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM catalog.option_groups x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'catalog.options', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM catalog.options x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'catalog.menu_item_option_groups', jsonb_agg(to_jsonb(x) ORDER BY menu_item_id, option_group_id)
    FROM catalog.menu_item_option_groups x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'orders.orders', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM orders.orders x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'orders.order_items', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM orders.order_items x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'orders.order_adjustments', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM orders.order_adjustments x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'orders.order_item_options', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM orders.order_item_options x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'shared.audit_entries', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM shared.audit_entries x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'shared.idempotency_records', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM shared.idempotency_records x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'shared.outbox_events', jsonb_agg(to_jsonb(x) ORDER BY event_id)
    FROM shared.outbox_events x WHERE store_id IN (TABLE stores)
    UNION ALL
    SELECT 'shared.write_guards', jsonb_agg(to_jsonb(x) ORDER BY id)
    FROM shared.write_guards x WHERE store_id IN (TABLE stores)
)
SELECT name, coalesce(jsonb_array_length(rows), 0) AS row_count,
       encode(sha256(convert_to(coalesce((
           SELECT jsonb_agg(row_data - ARRAY[
               'created_at_kst', 'updated_at_kst', 'ordered_at_kst',
               'occurred_at_kst', 'succeeded_at_kst', 'expires_at_kst'
           ] ORDER BY pos)
           FROM jsonb_array_elements(rows) WITH ORDINALITY AS r(row_data, pos)
       ), '[]'::jsonb)::text, 'UTF8')), 'hex') AS digest
FROM snapshots ORDER BY name;
COMMIT;
