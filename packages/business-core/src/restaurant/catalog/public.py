"""Public services for REST and later tool consumers."""

from restaurant.catalog.service.catalog import CatalogService, InvalidCatalogInput

__all__ = ["CatalogService", "InvalidCatalogInput"]
