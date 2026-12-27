from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.catalog.public import CatalogVariant, Offer, PriceApproval
from restaurant.catalog.service.changes import check_plan, pizza_quote, require_approval
from restaurant.shared.idempotency import BusinessRejected, InputHasher
from restaurant.shared.money import Money

A, B, ITEM, OTHER, ACTOR, PROOF = (UUID(int=i) for i in range(1, 7))
NOW = datetime(2026, 12, 27, tzinfo=UTC)
HASHER = InputHasher(1, {1: b"x" * 32})
CURRENT = Offer(A, ITEM, 4, Money.won(18000), "on_sale")
PIZZA = CatalogVariant(A, ITEM, "pizza", "counter", "L")


def quote(variant=PIZZA, offer=CURRENT):
    return pizza_quote(A, [offer], Money.won(1000), lambda *_: variant)


def test_pizza_quote_is_exact_and_store_bound():
    plan = quote()
    assert plan["items"] == [
        dict(
            menu_item_id=str(ITEM),
            version=4,
            price=Money.won(18000).to_contract(),
            sale_status="on_sale",
            new_price=Money.won(19000).to_contract(),
            new_sale_status="on_sale",
            channel="counter",
            size="L",
        )
    ]
    check_plan(A, [CURRENT], plan, lambda *_: PIZZA)
    for stale in (
        replace(CURRENT, version=5),
        replace(CURRENT, price=Money.won(17000)),
        replace(CURRENT, status="sold_out"),
    ):
        with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
            check_plan(A, [stale], plan, lambda *_: PIZZA)
    with pytest.raises(BusinessRejected):
        check_plan(B, [CURRENT], plan, lambda *_: PIZZA)
    with pytest.raises(BusinessRejected):
        check_plan(A, [CURRENT], plan, lambda *_: replace(PIZZA, size="M"))


@pytest.mark.parametrize(
    "variant",
    [
        None,
        replace(PIZZA, kind="side"),
        replace(PIZZA, kind="set"),
        replace(PIZZA, kind="topping"),
        replace(PIZZA, store_id=B),
        replace(PIZZA, item_id=OTHER),
        replace(PIZZA, channel=" "),
    ],
)
def test_only_explicit_pizza_variants_are_quoted(variant):
    with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
        quote(variant)


def test_overflow_and_tampered_increase_fail():
    with pytest.raises(BusinessRejected):
        quote(offer=replace(CURRENT, price=Money.won(2**63 - 1)))
    with pytest.raises(BusinessRejected):
        check_plan(
            A, [CURRENT], dict(quote(), increase=Money.won(500).to_contract()), lambda *_: PIZZA
        )


def test_server_approval_is_bound_to_actor_store_expiry_and_exact_plan():
    plan = quote()
    proof = PriceApproval(
        PROOF, A, ACTOR, PriceApproval.digest(plan, HASHER), NOW + timedelta(minutes=1)
    )
    require_approval(proof, PROOF, A, ACTOR, plan, HASHER, NOW)
    for invalid in (
        True,
        None,
        replace(proof, id=OTHER),
        replace(proof, actor_id=OTHER),
        replace(proof, store_id=B),
        replace(proof, expires_at=NOW),
        replace(proof, plan_hash=HASHER.digest(plan)),
        replace(proof, plan_hash=PriceApproval.digest(quote(replace(PIZZA, size="M")), HASHER)),
    ):
        with pytest.raises(BusinessRejected, match="APPROVAL"):
            require_approval(invalid, PROOF, A, ACTOR, plan, HASHER, NOW)


def test_single_sale_change_preserves_price_and_does_not_use_pin():
    line = dict(
        quote()["items"][0],
        channel=None,
        size=None,
        new_price=CURRENT.price.to_contract(),
        new_sale_status="sold_out",
    )
    plan = dict(store_id=str(A), items=[line], increase=None)
    assert not check_plan(A, [CURRENT], plan, lambda *_: None)
    with pytest.raises(BusinessRejected):
        check_plan(A, [CURRENT, CURRENT], dict(plan, items=[line, line]), lambda *_: None)
    with pytest.raises(BusinessRejected):
        check_plan(
            A, [CURRENT], dict(plan, items=[dict(line, new_sale_status="on_sale")]), lambda *_: None
        )
    assert check_plan(A, [CURRENT], dict(quote(), increase=None), lambda *_: PIZZA)


@pytest.mark.parametrize("denied", [False, 1, None])
def test_non_manager_cannot_even_replay_or_quote(denied):
    from restaurant.access.public import AuthenticatedUser, PermissionDeniedError
    from restaurant.catalog.public import CatalogChanges, CatalogPolicy, CatalogService

    catalog = CatalogService(None, AuthenticatedUser(ACTOR), A)
    policy = CatalogPolicy(lambda *_: denied, lambda *_: PIZZA, lambda *_: None)
    changes = CatalogChanges(catalog, policy)
    with pytest.raises(PermissionDeniedError):
        changes.quote([ITEM], Money.won(1000))
    with pytest.raises(PermissionDeniedError):
        changes.apply(quote(), approval_id=PROOF, key="abc", correlation_id=OTHER, hasher=HASHER)


def test_single_item_quote_reads_server_values_and_mapping():
    from restaurant.catalog.service.changes import item_quote

    plan = item_quote(A, CURRENT, Money.won(17500), None, lambda *_: PIZZA)
    assert plan["increase"] is None
    assert plan["items"][0]["new_price"] == Money.won(17500).to_contract()
    assert check_plan(A, [CURRENT], plan, lambda *_: PIZZA)
    sale = item_quote(A, CURRENT, None, "sold_out", lambda *_: None)
    assert sale["items"][0]["new_price"] == CURRENT.price.to_contract()
    assert not check_plan(A, [CURRENT], sale, lambda *_: None)
    with pytest.raises(BusinessRejected):
        item_quote(A, CURRENT, Money.won(17500), None, lambda *_: None)


def test_malformed_server_proof_does_not_authorize():
    plan = quote()
    proof = PriceApproval(PROOF, A, ACTOR, True, NOW + timedelta(minutes=1))
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        require_approval(proof, PROOF, A, ACTOR, plan, HASHER, NOW)


def test_batch_rechecks_all_variants_and_never_bundles_a_sale_change():
    rows = [CURRENT, replace(CURRENT, item=OTHER, price=Money.won(21000))]
    variants = {ITEM: PIZZA, OTHER: replace(PIZZA, item_id=OTHER, channel="pickup", size="M")}

    def resolve(store, item):
        assert store == A
        return variants[item]

    plan = pizza_quote(A, rows, Money.won(1000), resolve)
    assert [item["new_price"]["amount"] for item in plan["items"]] == [19000, 22000]
    assert check_plan(A, rows, plan, resolve)
    variants[OTHER] = replace(variants[OTHER], kind="set")
    with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
        check_plan(A, rows, plan, resolve)
    variants[OTHER] = replace(variants[OTHER], kind="pizza")
    plan["items"][1]["new_sale_status"] = "sold_out"
    with pytest.raises(BusinessRejected, match="PLAN_MISMATCH"):
        check_plan(A, rows, plan, resolve)
    with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
        pizza_quote(A, [CURRENT, CURRENT], Money.won(1000), resolve)
