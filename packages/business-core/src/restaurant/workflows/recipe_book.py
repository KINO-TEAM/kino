"""SIM-30 recipe commands for authenticated rehearsal sessions."""

from restaurant.inventory.public import Recipe, Requirements, Selection, pin, save_recipe
from restaurant.workflows.rehearsal import execute


def publish(session, recipe: Recipe, key: str) -> Recipe:
    return execute(session, "sim.recipe.publish", recipe, key, save_recipe)


def freeze(session, selection: Selection, key: str) -> Requirements:
    return execute(session, "sim.recipe.pin", selection, key, pin)
