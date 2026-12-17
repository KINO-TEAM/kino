-- 로컬 개발용 가짜 매장과 사용자(./kino db seed). 실제 매장·사람의 정보를 넣지 않는다.
-- 여러 번 실행해도 이미 있는 행은 바꾸지 않는다. 매장 A의 ID는 POS 화면 Mock과 같다.
INSERT INTO access.stores (id, name, created_at) VALUES
  ('00000000-0000-4000-8000-00000000d001', '개발용 매장 A', now()),
  ('00000000-0000-4000-8000-00000000d002', '개발용 매장 B', now())
ON CONFLICT DO NOTHING;

INSERT INTO access.users (id, display_name, created_at) VALUES
  ('00000000-0000-4000-8000-00000000a001', '매장 A 사장', now()),
  ('00000000-0000-4000-8000-00000000a002', '매장 A 직원', now()),
  ('00000000-0000-4000-8000-00000000b001', '매장 B 사장', now())
ON CONFLICT DO NOTHING;

INSERT INTO access.memberships (store_id, user_id, role, created_at) VALUES
  ('00000000-0000-4000-8000-00000000d001', '00000000-0000-4000-8000-00000000a001', 'owner', now()),
  ('00000000-0000-4000-8000-00000000d001', '00000000-0000-4000-8000-00000000a002', 'staff', now()),
  ('00000000-0000-4000-8000-00000000d002', '00000000-0000-4000-8000-00000000b001', 'owner', now())
ON CONFLICT DO NOTHING;
