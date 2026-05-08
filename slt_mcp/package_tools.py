"""
MCP tool wrappers for package search, filter, and comparison.

All tools accept catalog='all' (the default) which searches across
every SLT product — postpaid, prepaid, add-ons, voice, VAS, etc.
Agents no longer need to know which specific catalog to use.
"""

import json
from typing import Optional, List

from slt_mcp.catalog import (
    get_catalog,
    resolve_catalog_name,
    CATALOGS,
    CATALOG_ALIASES,
    CATALOG_DESCRIPTIONS,
    all_packages,
    time_bands,
    play_configurations,
    fibre_call_charges,
    megaline_call_charges,
    volte_call_charges,
)
from slt_mcp.package_search import (
    search_packages,
    filter_packages,
    filter_packages_by_range,
    filter_packages_by_keyword,
    sort_packages,
    get_package_by_id,
    get_unique_values,
    compare_packages,
    search_packages_advanced,
    get_package_summary,
    format_package_list,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _get_catalog_error(attempted: str) -> str:
    available = ", ".join(CATALOGS.keys())
    aliases = ", ".join(sorted(CATALOG_ALIASES.keys()))
    return (
        f"Catalog '{attempted}' not found. "
        f"Use one of: {available}. "
        f"Tip: use 'all' to search every catalog at once. "
        f"Aliases also accepted: {aliases}"
    )


def _resolve(catalog: str) -> Optional[List[dict]]:
    return get_catalog(catalog)


# ---------------------------------------------------------------------------
# Search tools
# ---------------------------------------------------------------------------

def search_packages_tool(
    catalog: str,
    query: str,
    search_fields: Optional[List[str]] = None,
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    results = search_packages(packages, query, search_fields)
    return json.dumps(
        {
            "success": True,
            "catalog": resolve_catalog_name(catalog),
            "query": query,
            "count": len(results),
            "packages": results,
        },
        indent=2,
    )


def filter_packages_tool(catalog: str, **filters) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)
    if not filters:
        return json.dumps({"success": False, "error": "No filters provided."}, indent=2)

    results = filter_packages(packages, **filters)
    return json.dumps(
        {"success": True, "catalog": resolve_catalog_name(catalog),
         "filters": filters, "count": len(results), "packages": results},
        indent=2,
    )


def filter_by_price_range_tool(
    catalog: str,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    # All entries now have a normalized 'price' field
    results = filter_packages_by_range(packages, "price", min_price, max_price)
    return json.dumps(
        {
            "success": True,
            "catalog": resolve_catalog_name(catalog),
            "price_range": {"min": min_price, "max": max_price},
            "count": len(results),
            "packages": results,
        },
        indent=2,
    )


def filter_by_features_tool(
    catalog: str, features: List[str], match_all: bool = False
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    results = filter_packages_by_keyword(packages, "features", features, match_all)
    return json.dumps(
        {
            "success": True, "catalog": resolve_catalog_name(catalog),
            "features": features, "match_all": match_all,
            "count": len(results), "packages": results,
        },
        indent=2,
    )


def list_packages_tool(
    catalog: str,
    limit: Optional[int] = None,
    sort_by: Optional[str] = None,
    sort_descending: bool = False,
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    results = packages
    if sort_by:
        results = sort_packages(packages, sort_by, sort_descending)
    if limit:
        results = results[:limit]

    return json.dumps(
        {
            "success": True,
            "catalog": resolve_catalog_name(catalog),
            "total_count": len(packages),
            "returned_count": len(results),
            "limit": limit,
            "sort_by": sort_by,
            "packages": results,
        },
        indent=2,
    )


def get_package_details_tool(catalog: str, package_id: str) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    pkg = get_package_by_id(packages, package_id)
    if not pkg:
        return json.dumps(
            {
                "success": False,
                "error": f"Package '{package_id}' not found in catalog '{resolve_catalog_name(catalog)}'",
                "tip": "Use catalog='all' to search every catalog at once.",
            },
            indent=2,
        )

    return json.dumps(
        {"success": True, "package": pkg, "summary": get_package_summary(pkg)},
        indent=2,
    )


def compare_packages_tool(
    catalog: str,
    package_ids: List[str],
    comparison_fields: Optional[List[str]] = None,
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    comparison = compare_packages(packages, package_ids, comparison_fields)
    return json.dumps(
        {
            "success": True,
            "catalog": resolve_catalog_name(catalog),
            "compared_count": len(comparison),
            "comparison": comparison,
        },
        indent=2,
    )


def get_categories_tool(catalog: str) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    categories = get_unique_values(packages, "category")
    return json.dumps(
        {"success": True, "catalog": resolve_catalog_name(catalog), "categories": categories},
        indent=2,
    )


def get_technologies_tool(catalog: str) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    technologies = get_unique_values(packages, "technology")
    return json.dumps(
        {"success": True, "catalog": resolve_catalog_name(catalog), "technologies": technologies},
        indent=2,
    )


def advanced_search_tool(
    catalog: str,
    text_query: Optional[str] = None,
    filters: Optional[dict] = None,
    price_range: Optional[dict] = None,
    sort_by: Optional[str] = None,
    sort_descending: bool = False,
    limit: Optional[int] = None,
) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    range_filters = {"price": price_range} if price_range else None

    results = search_packages_advanced(
        packages,
        text_query=text_query,
        filters=filters,
        range_filters=range_filters,
        sort_by=sort_by,
        sort_descending=sort_descending,
        limit=limit,
    )
    return json.dumps(
        {
            "success": True,
            "catalog": resolve_catalog_name(catalog),
            "query_params": {"text_query": text_query, "filters": filters,
                             "price_range": price_range, "sort_by": sort_by},
            "count": len(results),
            "packages": results,
        },
        indent=2,
    )


def get_catalog_info_tool(catalog: str) -> str:
    packages = _resolve(catalog)
    if packages is None:
        return json.dumps({"success": False, "error": _get_catalog_error(catalog)}, indent=2)

    all_fields: set = set()
    for pkg in packages:
        all_fields.update(pkg.keys())

    prices = [pkg.get("price", 0) for pkg in packages if pkg.get("price", 0) > 0]
    price_info = {
        "min": min(prices) if prices else None,
        "max": max(prices) if prices else None,
        "count": len(prices),
    }

    canonical = resolve_catalog_name(catalog)
    return json.dumps(
        {
            "success": True,
            "catalog": canonical,
            "description": CATALOG_DESCRIPTIONS.get(canonical, ""),
            "total_packages": len(packages),
            "available_fields": sorted(list(all_fields)),
            "price_info": price_info,
        },
        indent=2,
    )


# ---------------------------------------------------------------------------
# Voice-specific read-only tools
# ---------------------------------------------------------------------------

def get_voice_time_bands_tool() -> str:
    return json.dumps(
        {
            "success": True,
            "time_bands": time_bands,
            "description": "Active Hours vs Leisure Hours determine which call rates apply",
        },
        indent=2,
    )


def get_voice_charges_by_technology_tool(technology: str = "") -> str:
    from slt_mcp.catalog import voice_charges_catalog

    catalog_entries = voice_charges_catalog
    if technology:
        catalog_entries = [e for e in catalog_entries if e.get("technology", "").lower() == technology.lower()]

    grouped: dict = {}
    for charge in catalog_entries:
        bundle = charge.get("bundle_type", "Unknown")
        grouped.setdefault(bundle, []).append(charge)

    return json.dumps(
        {
            "success": True,
            "technology_filter": technology if technology else "All",
            "total_charges": len(catalog_entries),
            "grouped_by_bundle": grouped,
        },
        indent=2,
    )


def get_voice_play_configurations_tool() -> str:
    return json.dumps(
        {
            "success": True,
            "play_configurations": play_configurations,
            "description": "Single/Double/Triple Play show which services are bundled",
        },
        indent=2,
    )
