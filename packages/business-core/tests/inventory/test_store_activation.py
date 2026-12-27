"""Opening a store may verify recorded balances and recipes, never replace them."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from restaurant.inventory.public import Ingredient, Recipe, activate_recipe, opening_balance, stock

from fixtures.atomic import Store

A, B, ACTOR = (UUID(int=i) for i in range(1, 4))
DOUGH = ("도우", "g")
FIRST = Recipe(A, "L", 1, (Ingredient(*DOUGH, 415),))


class StoreJournal(Store):
    store = A


@pytest.fixture
def journal():
    return StoreJournal({(A, ACTOR)}, datetime(2026, 1, 1, tzinfo=UTC))


def test_changed_opening_never_overwrites_reserved_or_consumed(journal):
    with journal.transaction(A, ACTOR, "opening") as tx:
        assert opening_balance(tx, DOUGH, 1000) == stock.Balance(1000, 0, 0)
        assert tx.load(A, "balance", DOUGH) is None
        balance = stock.Balance(1000, 235, 415)
        tx.save(A, "balance", DOUGH, balance)
        assert opening_balance(tx, DOUGH, 1000) == balance
        with pytest.raises(RuntimeError, match="opening stock changed"):
            opening_balance(tx, DOUGH, 1001)
        assert tx.load(A, "balance", DOUGH) == balance
        assert opening_balance(tx, DOUGH, 1000).available == 350


def test_recipe_replay_is_read_only_and_cannot_redefine_a_version(journal):
    with journal.transaction(A, ACTOR, "publish") as tx:
        assert activate_recipe(tx, FIRST) is True
        before = tx.rows.copy()
        assert activate_recipe(tx, FIRST) is False
        with pytest.raises(RuntimeError, match="recipe mismatch"):
            activate_recipe(tx, replace(FIRST, ingredients=(Ingredient(*DOUGH, 416),)))
        assert tx.rows == before


def test_recipe_downgrade_and_version_gap_cannot_move_current_revision(journal):
    with journal.transaction(A, ACTOR, "publish") as tx:
        assert activate_recipe(tx, FIRST)
        second = replace(FIRST, version=2)
        assert activate_recipe(tx, second)
        before = tx.rows.copy()
        for version in (1, 4):
            with pytest.raises(RuntimeError, match="recipe mismatch"):
                activate_recipe(tx, replace(FIRST, version=version))
            assert tx.rows == before
        assert activate_recipe(tx, second) is False


def test_foreign_recipe_is_rejected_before_publication(journal):
    with journal.transaction(A, ACTOR, "publish") as tx:
        with pytest.raises(PermissionError):
            activate_recipe(tx, replace(FIRST, store=B))
        assert tx.rows == {}
