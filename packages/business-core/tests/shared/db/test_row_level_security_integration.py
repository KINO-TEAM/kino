"""새 테이블이 매장 격리를 빠뜨리거나 앱 계정이 RLS를 피해 갈 수 있으면 여기서 실패한다."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration

USER_SCHEMAS = "n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'"

TABLES = text(
    f"""
    SELECT n.nspname || '.' || c.relname AS name, c.relrowsecurity AS enabled,
           EXISTS (SELECT FROM pg_attribute a
                   WHERE a.attrelid = c.oid AND a.attname = 'store_id' AND NOT a.attisdropped)
             AS has_store,
           ARRAY(SELECT command FROM (VALUES
                   ('SELECT', has_any_column_privilege('kino_app', c.oid, 'SELECT')),
                   ('INSERT', has_any_column_privilege('kino_app', c.oid, 'INSERT')),
                   ('UPDATE', has_any_column_privilege('kino_app', c.oid, 'UPDATE')),
                   ('DELETE', has_table_privilege('kino_app', c.oid, 'DELETE'))
                 ) AS g (command, granted) WHERE granted) AS commands,
           ARRAY(SELECT jsonb_build_object(
                   'command', CASE p.polcmd WHEN 'r' THEN 'SELECT' WHEN 'a' THEN 'INSERT'
                                            WHEN 'w' THEN 'UPDATE' WHEN 'd' THEN 'DELETE'
                                            ELSE 'ALL' END,
                   'permissive', p.polpermissive,
                   -- 역할 0은 PUBLIC이다. 물려받은 역할의 policy도 앱 계정에 적용된다.
                   'for_app', EXISTS (
                     SELECT FROM unnest(p.polroles) AS r
                     WHERE CASE WHEN r = 0 THEN true ELSE pg_has_role('kino_app', r, 'USAGE') END),
                   'using', pg_get_expr(p.polqual, c.oid),
                   'check', pg_get_expr(p.polwithcheck, c.oid))
                 FROM pg_policy p WHERE p.polrelid = c.oid) AS policies
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'p') AND {USER_SCHEMAS}
    """
)

STORE = "SELECT current_store_id() AS current_store_id"
# 다른 조건이 필요한 테이블만 이유와 함께 적는다.
CONDITIONS = {
    "access.stores": f"(id = ( {STORE}))",
    # 소속을 확인하기 전이라 매장 문맥이 없다. 사용자 문맥으로 자기 소속만 본다.
    "access.memberships": "(user_id = ( SELECT current_user_id() AS current_user_id))",
}


def effective_conditions(policy: dict, command: str) -> list[str | None]:
    """policy가 그 명령에 실제로 거는 조건. WITH CHECK가 없으면 PostgreSQL은 USING을 쓴다."""
    written = policy["using"] if policy["check"] is None else policy["check"]
    return {"INSERT": [written], "UPDATE": [policy["using"], written]}.get(
        command, [policy["using"]]
    )


def isolation_problems(connection) -> list[str]:
    """여러 policy의 결합 결과가 매장 조건 하나와 같은지 본다.

    허용(PERMISSIVE) policy끼리는 OR, 제한(RESTRICTIVE) policy는 AND로 합쳐진다. 허용 policy가
    모두 기대한 조건이면 OR 결과도 그 조건이고, 제한 policy는 범위를 좁히기만 한다. 제한 policy만
    있으면 아무 행도 열리지 않으므로 허용 policy로 세지 않는다.
    """
    problems = []
    for row in connection.execute(TABLES):
        if not (row.has_store or row.commands):
            continue
        expected = CONDITIONS.get(row.name, f"(store_id = ( {STORE}))")
        if not row.enabled:
            problems.append(f"{row.name}: ENABLE ROW LEVEL SECURITY 없음")
        permissive = [policy for policy in row.policies if policy["permissive"]]
        if row.commands and not permissive:
            problems.append(f"{row.name}: policy 없음")
        # 하나라도 느슨하면 OR로 격리가 풀린다. 지금 앱 계정에 적용되지 않는 policy도 역할이나
        # 권한이 바뀌면 열리므로 함께 거부한다.
        problems += [
            f"{row.name}: policy 조건이 다름 {condition}"
            for policy in permissive
            for condition in (policy["using"], policy["check"])
            if condition is not None and " ".join(condition.split()) != expected
        ]
        for command in row.commands:
            applied = [p for p in permissive if p["for_app"] and p["command"] in (command, "ALL")]
            if not applied:
                problems.append(f"{row.name}: {command}에 적용되는 허용 policy 없음")
            if any(None in effective_conditions(policy, command) for policy in applied):
                problems.append(f"{row.name}: {command} policy에 조건 없음")
    return problems


BYPASSES = {
    "역할 속성": """
        SELECT rolname FROM pg_roles WHERE rolname = 'kino_app'
        AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)
    """,
    # 멤버가 되면 SET ROLE로 테이블 소유자나 우회 가능한 역할이 될 수 있다.
    "다른 역할의 멤버": """
        SELECT rolname FROM pg_roles
        WHERE rolname <> 'kino_app' AND pg_has_role('kino_app', oid, 'MEMBER')
    """,
    # 소유자는 RLS를 적용받지 않고 끌 수도 있다.
    "소유한 객체": """
        SELECT classid::regclass || ' ' || objid FROM pg_shdepend
        WHERE refobjid = 'kino_app'::regrole AND deptype = 'o'
    """,
    "만들기 권한": f"""
        SELECT nspname FROM pg_namespace n
        WHERE {USER_SCHEMAS} AND has_schema_privilege('kino_app', n.oid, 'CREATE')
        UNION ALL SELECT datname FROM pg_database WHERE datname = current_database()
        AND has_database_privilege('kino_app', oid, 'CREATE, TEMPORARY')
    """,
    # TRUNCATE와 외래 키 검사는 RLS를 거치지 않고, 트리거는 다른 계정의 쓰기에 끼어든다.
    "TRUNCATE·REFERENCES·TRIGGER·MAINTAIN": f"""
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p') AND {USER_SCHEMAS}
        AND (has_table_privilege('kino_app', c.oid, 'TRUNCATE, TRIGGER, MAINTAIN')
             OR has_any_column_privilege('kino_app', c.oid, 'REFERENCES'))
    """,
    # 소유자 권한으로 도는 함수와 뷰는 호출한 앱 계정의 RLS를 적용하지 않는다.
    "SECURITY DEFINER 함수": f"""
        SELECT p.oid::regprocedure::text
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE p.prosecdef AND {USER_SCHEMAS}
        AND has_function_privilege('kino_app', p.oid, 'EXECUTE')
    """,
    "소유자 권한 뷰": f"""
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('v', 'm') AND {USER_SCHEMAS}
        AND has_any_column_privilege('kino_app', c.oid, 'SELECT, INSERT, UPDATE')
        AND NOT (c.relkind = 'v' AND EXISTS (
            SELECT FROM pg_options_to_table(c.reloptions)
            WHERE option_name = 'security_invoker' AND option_value::boolean))
    """,
}


def bypasses(connection) -> dict[str, list[str]]:
    found = {name: list(connection.scalars(text(sql))) for name, sql in BYPASSES.items()}
    return {name: items for name, items in found.items() if items}


OWN_STORE = "store_id = (SELECT public.current_store_id())"
GOOD = f"CREATE POLICY good ON public.probe USING ({OWN_STORE}) WITH CHECK ({OWN_STORE})"


def probe_problems(connection, *policies: str) -> list[str]:
    """SELECT·INSERT를 연 매장 테이블에 policy를 걸고 검사한 뒤 되돌린다."""
    for statement in (
        "CREATE TABLE public.probe (store_id uuid NOT NULL)",
        "GRANT SELECT, INSERT ON public.probe TO kino_app",
        "ALTER TABLE public.probe ENABLE ROW LEVEL SECURITY",
        *policies,
    ):
        connection.execute(text(statement))
    problems = isolation_problems(connection)
    connection.rollback()
    return problems


def test_every_store_table_is_isolated(migrator_engine):
    with migrator_engine.connect() as connection:
        names = {row.name for row in connection.execute(TABLES)}
        assert {"access.stores", "access.memberships"} <= names
        assert isolation_problems(connection) == []


@pytest.mark.parametrize(
    ("statements", "problem"),
    [
        ([], "ENABLE ROW LEVEL SECURITY 없음"),
        (["ALTER TABLE public.probe ENABLE ROW LEVEL SECURITY"], "policy 없음"),
        (["CREATE POLICY p ON public.probe USING (true)"], "policy 조건이 다름 true"),
        (
            [
                "CREATE POLICY p ON public.probe"
                " USING (store_id = (SELECT public.current_store_id())) WITH CHECK (true)"
            ],
            "policy 조건이 다름 true",
        ),
    ],
    ids=["no-rls", "no-policy", "open-using", "open-check"],
)
def test_missing_isolation_is_detected(migrator_engine, statements, problem):
    with migrator_engine.connect() as connection:
        connection.execute(text("CREATE TABLE public.probe (store_id uuid)"))
        connection.execute(text("GRANT SELECT, INSERT ON public.probe TO kino_app"))
        for statement in statements:
            connection.execute(text(statement))
        problems = isolation_problems(connection)
        connection.rollback()
    assert f"public.probe: {problem}" in problems


def test_documented_policy_passes(migrator_engine):
    """packages/business-core/README.md의 예시와 같은 모양."""
    with migrator_engine.connect() as connection:
        for statement in (
            "CREATE TABLE public.probe (store_id uuid NOT NULL)",
            "GRANT SELECT, INSERT, UPDATE ON public.probe TO kino_app",
            "ALTER TABLE public.probe ENABLE ROW LEVEL SECURITY",
            "CREATE POLICY store_isolation ON public.probe"
            " USING (store_id = (SELECT public.current_store_id()))"
            " WITH CHECK (store_id = (SELECT public.current_store_id()))",
        ):
            connection.execute(text(statement))
        problems = isolation_problems(connection)
        connection.rollback()
    assert problems == []


@pytest.mark.parametrize(
    ("policies", "expected"),
    [
        (
            [GOOD, "CREATE POLICY extra ON public.probe FOR SELECT TO PUBLIC USING (true)"],
            ["policy 조건이 다름 true"],
        ),
        (
            [GOOD, "CREATE POLICY extra ON public.probe FOR INSERT TO kino_app WITH CHECK (true)"],
            ["policy 조건이 다름 true"],
        ),
        (
            [GOOD, "CREATE POLICY extra ON public.probe FOR SELECT USING (store_id IS NOT NULL)"],
            ["policy 조건이 다름 (store_id IS NOT NULL)"],
        ),
        (
            [GOOD, "CREATE POLICY extra ON public.probe TO kino_migrator USING (true)"],
            ["policy 조건이 다름 true"],
        ),
        (
            [GOOD.replace(" USING", " TO kino_migrator USING")],
            ["SELECT에 적용되는 허용 policy 없음", "INSERT에 적용되는 허용 policy 없음"],
        ),
        (
            [f"CREATE POLICY p ON public.probe FOR SELECT USING ({OWN_STORE})"],
            ["INSERT에 적용되는 허용 policy 없음"],
        ),
        (
            [
                f"CREATE POLICY r ON public.probe FOR SELECT USING ({OWN_STORE})",
                "CREATE POLICY w ON public.probe FOR INSERT",
            ],
            ["INSERT policy에 조건 없음"],
        ),
        (
            [GOOD.replace(" USING", " AS RESTRICTIVE USING")],
            [
                "policy 없음",
                "SELECT에 적용되는 허용 policy 없음",
                "INSERT에 적용되는 허용 policy 없음",
            ],
        ),
        (
            # 제한 policy가 지금은 막아 주더라도 느슨한 허용 policy는 남기지 않는다.
            [
                GOOD.replace(" USING", " AS RESTRICTIVE USING"),
                "CREATE POLICY extra ON public.probe USING (true)",
            ],
            ["policy 조건이 다름 true"],
        ),
    ],
    ids=[
        "extra-public-read",
        "extra-app-write",
        "extra-other-condition",
        "extra-other-role",
        "wrong-role",
        "read-only",
        "insert-without-condition",
        "restrictive-only",
        "restrictive-hides-open",
    ],
)
def test_combined_policies_must_still_isolate(migrator_engine, policies, expected):
    with migrator_engine.connect() as connection:
        problems = probe_problems(connection, *policies)
    assert problems == [f"public.probe: {problem}" for problem in expected]


@pytest.mark.parametrize(
    "policies",
    [
        [f"CREATE POLICY p ON public.probe USING ({OWN_STORE})"],
        [
            f"CREATE POLICY r ON public.probe FOR SELECT TO kino_app USING ({OWN_STORE})",
            f"CREATE POLICY w ON public.probe FOR INSERT TO kino_app WITH CHECK ({OWN_STORE})",
        ],
        [GOOD, "CREATE POLICY narrow ON public.probe AS RESTRICTIVE USING (store_id IS NOT NULL)"],
    ],
    ids=["using-for-both", "split-by-command", "extra-restrictive"],
)
def test_other_safe_policies_pass(migrator_engine, policies):
    with migrator_engine.connect() as connection:
        assert probe_problems(connection, *policies) == []


def test_extra_permissive_policy_really_opens_other_stores(migrator_engine, app_engine):
    """검사의 전제를 실제 동작으로 확인한다. 허용은 OR로 넓히고 제한은 AND로 좁힌다."""
    visible = text("SELECT count(*) FROM public.policy_probe")
    counts = []
    with migrator_engine.begin() as connection:
        for statement in (
            "CREATE TABLE public.policy_probe (store_id uuid NOT NULL)",
            "GRANT SELECT ON public.policy_probe TO kino_app",
            "ALTER TABLE public.policy_probe ENABLE ROW LEVEL SECURITY",
            GOOD.replace("public.probe", "public.policy_probe"),
            "INSERT INTO public.policy_probe VALUES (gen_random_uuid())",
        ):
            connection.execute(text(statement))
    try:
        for change in (
            None,
            "CREATE POLICY extra ON public.policy_probe FOR SELECT TO PUBLIC USING (true)",
            "CREATE POLICY narrow ON public.policy_probe AS RESTRICTIVE USING (false)",
        ):
            if change:
                with migrator_engine.begin() as connection:
                    connection.execute(text(change))
            with app_engine.connect() as connection:
                counts.append(connection.scalar(visible))
    finally:
        with migrator_engine.begin() as connection:
            connection.execute(text("DROP TABLE public.policy_probe"))
    assert counts == [0, 1, 0]


def test_app_role_has_no_way_around_rls(migrator_engine):
    with migrator_engine.connect() as connection:
        assert bypasses(connection) == {}


@pytest.mark.parametrize(
    ("statement", "kind"),
    [
        ("GRANT TRUNCATE ON access.stores TO kino_app", "TRUNCATE·REFERENCES·TRIGGER·MAINTAIN"),
        (
            "GRANT REFERENCES (id) ON access.stores TO kino_app",
            "TRUNCATE·REFERENCES·TRIGGER·MAINTAIN",
        ),
        ("GRANT CREATE ON SCHEMA access TO kino_app", "만들기 권한"),
        (
            "CREATE FUNCTION public.leak() RETURNS bigint LANGUAGE sql SECURITY DEFINER"
            " AS 'SELECT count(*) FROM access.stores'",
            "SECURITY DEFINER 함수",
        ),
        (
            "CREATE VIEW public.leak AS SELECT * FROM access.stores;"
            " GRANT SELECT ON public.leak TO kino_app",
            "소유자 권한 뷰",
        ),
    ],
)
def test_a_way_around_rls_is_detected(migrator_engine, statement, kind):
    with migrator_engine.connect() as connection:
        for part in statement.split(";"):
            connection.execute(text(part))
        found = bypasses(connection)
        connection.rollback()
    assert list(found) == [kind]


@pytest.mark.parametrize(
    "statement",
    [
        "SET ROLE kino_migrator",
        "ALTER TABLE access.stores DISABLE ROW LEVEL SECURITY",
        "DROP POLICY store_isolation ON access.stores",
        "ALTER ROLE kino_app BYPASSRLS",
        # row_security를 끄면 가려진 행을 보여 주는 대신 오류가 난다.
        "SET LOCAL row_security = off; SELECT * FROM access.stores",
    ],
)
def test_app_role_cannot_turn_rls_off(app_engine, statement):
    with app_engine.connect() as connection, pytest.raises(DBAPIError) as caught:
        for part in statement.split(";"):
            connection.execute(text(part))
    assert caught.value.orig.sqlstate == "42501"
