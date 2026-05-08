"""
Package search and filtering utilities for SLT packages.

Provides comprehensive search, filter, and comparison capabilities
for all SLT product packages (broadband, voice, add-ons, etc.).
"""

import re
from typing import Any

# Bidirectional spelling variants normalised to a single form in both query and blob
_WORD_SYNONYMS: dict[str, str] = {
    "fiber": "fibre",
    "fibr": "fibre",
    "4glte": "4g lte",
    "volte": "volte",  # keep consistent casing after lower()
}

# Default fields searched when no explicit list is given.
# Includes technology/data/speed so customers can say "adsl", "100gb", "100mbps", etc.
_DEFAULT_SEARCH_FIELDS = [
    "name",
    "category",
    "description",
    "features",
    "technology",
    "data",
    "speed",
    "type",
]

_COMPOUND_RE = re.compile(r"(\d+)(mbps|gbps|gb|mb|tb)\b", re.IGNORECASE)


def _normalise_query(q: str) -> list[str]:
    """
    Split a query string into normalised word tokens.

    Handles:
    - Case folding
    - Compound units: '200mbps' → ['200', 'mbps']
    - Spelling synonyms: 'fiber' → 'fibre'
    """
    q = _COMPOUND_RE.sub(r"\1 \2", q).lower().strip()
    words = [w for w in q.split() if w]
    return [_WORD_SYNONYMS.get(w, w) for w in words]


def _build_blob(pkg: dict, fields: list[str]) -> str:
    """Concatenate all searched field values into one searchable string."""
    parts: list[str] = []
    for field in fields:
        val = pkg.get(field)
        if val is None:
            continue
        if isinstance(val, list):
            parts.append(" ".join(str(v) for v in val))
        else:
            parts.append(str(val))
    blob = " ".join(parts).lower()
    # Apply same synonym normalisation to blob so 'fibre'/'fiber' both match
    for src, tgt in _WORD_SYNONYMS.items():
        blob = blob.replace(src, tgt)
    return blob


def search_packages(
    packages: list[dict],
    query: str,
    search_fields: list[str] | None = None,
    case_insensitive: bool = True,
) -> list[dict]:
    """
    Search packages by text query using word-based matching.

    Splits *query* into individual words and checks whether ALL words
    appear somewhere in the searched fields.

    Handles:
    - Case-insensitive matching
    - Spelling variants: 'fiber' matches 'Fibre'
    - Compound units: '200mbps' matches '200/100 Mbps'

    Default search fields: name, category, description, features, technology, data, speed, type.

    Args:
        packages: List of package dictionaries
        query: Search text (word-by-word partial matching)
        search_fields: Fields to search in; defaults to _DEFAULT_SEARCH_FIELDS
        case_insensitive: Whether to ignore case (default True)

    Returns:
        List of matching packages (preserves original order)
    """
    if not query:
        return packages

    fields = search_fields or _DEFAULT_SEARCH_FIELDS
    words = _normalise_query(query) if case_insensitive else [w for w in query.split() if w]

    results = []
    for pkg in packages:
        blob = _build_blob(pkg, fields)
        if all(w in blob for w in words):
            results.append(pkg)

    return results


def filter_packages(packages: list[dict], **criteria: Any) -> list[dict]:
    """
    Filter packages by multiple criteria.

    Args:
        packages: List of package dictionaries
        **criteria: Key=value pairs to filter by (case-insensitive for strings)

    Returns:
        List of packages matching all criteria
    """
    results = packages
    for field, value in criteria.items():
        if isinstance(value, str):
            val_lower = value.lower()
            results = [pkg for pkg in results if str(pkg.get(field, "")).lower() == val_lower]
        else:
            results = [pkg for pkg in results if pkg.get(field) == value]
    return results


def filter_packages_by_range(
    packages: list[dict],
    field: str,
    min_value: float | None = None,
    max_value: float | None = None,
) -> list[dict]:
    """
    Filter packages by numeric range.

    Args:
        packages: List of package dictionaries
        field: Field to filter by (e.g., 'price')
        min_value: Minimum value (inclusive)
        max_value: Maximum value (inclusive)

    Returns:
        Packages within the specified range
    """
    results = packages

    if min_value is not None:
        results = [pkg for pkg in results if pkg.get(field, 0) >= min_value]

    if max_value is not None:
        results = [pkg for pkg in results if pkg.get(field, float("inf")) <= max_value]

    return results


def filter_packages_by_keyword(
    packages: list[dict],
    field: str,
    keywords: list[str],
    match_all: bool = False,
) -> list[dict]:
    """
    Filter packages by checking if field contains keywords.

    Args:
        packages: List of package dictionaries
        field: Field to check (e.g., 'features', 'included_platforms')
        keywords: List of keywords to search for
        match_all: If True, package must have ALL keywords; else ANY

    Returns:
        Matching packages
    """
    if not keywords:
        return packages

    results = []
    for pkg in packages:
        field_value = pkg.get(field, [])

        # Handle string fields by converting to list
        if isinstance(field_value, str):
            field_value = [field_value]
        elif not isinstance(field_value, list):
            continue

        if match_all:
            if all(kw in field_value for kw in keywords):
                results.append(pkg)
        else:
            if any(kw in field_value for kw in keywords):
                results.append(pkg)

    return results


def sort_packages(
    packages: list[dict],
    field: str,
    reverse: bool = False,
) -> list[dict]:
    """
    Sort packages by a field.

    Missing or None values are sorted to the end (ascending) or beginning
    (descending) to avoid TypeError when field types are mixed.

    Args:
        packages: List of package dictionaries
        field: Field to sort by
        reverse: Sort in descending order

    Returns:
        Sorted list of packages
    """

    def _key(pkg: dict):
        val = pkg.get(field)
        # None/missing → sort to end; use (1, …) vs (0, …) sentinel
        if val is None:
            return (1, "")
        return (0, val)

    return sorted(packages, key=_key, reverse=reverse)


def get_package_by_id(packages: list[dict], package_id: str) -> dict | None:
    """Get a single package by ID."""
    for pkg in packages:
        if pkg.get("id") == package_id:
            return pkg
    return None


def get_package_by_name(packages: list[dict], name: str) -> dict | None:
    """Get a single package by exact name."""
    for pkg in packages:
        if pkg.get("name") == name:
            return pkg
    return None


def get_unique_values(packages: list[dict], field: str) -> list[Any]:
    """Get all unique values for a field across packages."""
    values = set()
    for pkg in packages:
        value = pkg.get(field)
        if value is not None:
            if isinstance(value, list):
                values.update(value)
            else:
                values.add(value)
    return sorted(values)


def compare_packages(
    packages: list[dict],
    package_ids: list[str],
    comparison_fields: list[str] | None = None,
) -> dict:
    """
    Compare multiple packages side-by-side.

    Args:
        packages: List of all packages
        package_ids: IDs of packages to compare
        comparison_fields: Fields to include (default: all common fields)

    Returns:
        Dictionary with comparison data for each package
    """
    comparison = {}

    for pkg_id in package_ids:
        pkg = get_package_by_id(packages, pkg_id)
        if pkg:
            if comparison_fields:
                comparison[pkg_id] = {k: pkg.get(k) for k in comparison_fields}
            else:
                comparison[pkg_id] = pkg

    return comparison


def recommend_package(
    packages: list[dict],
    requirements: dict,
    priority_field: str | None = None,
) -> dict | None:
    """
    Recommend a package based on requirements.

    Args:
        packages: List of packages
        requirements: Dict with filter criteria
        priority_field: Optional field to sort matches by (e.g., 'price')

    Returns:
        Best matching package or None
    """
    matches = filter_packages(packages, **requirements)

    if not matches:
        return None

    if priority_field:
        matches = sort_packages(matches, priority_field)

    return matches[0] if matches else None


def search_packages_advanced(
    packages: list[dict],
    text_query: str | None = None,
    filters: dict | None = None,
    range_filters: dict | None = None,
    keyword_filters: dict | None = None,
    sort_by: str | None = None,
    sort_descending: bool = False,
    limit: int | None = None,
) -> list[dict]:
    """
    Advanced search with multiple filter types.

    Args:
        packages: List of packages
        text_query: Text search query
        filters: Exact match filters {field: value}
        range_filters: Range filters {field: {min: x, max: y}}
        keyword_filters: Keyword filters {field: [keywords]}
        sort_by: Field to sort by
        sort_descending: Sort in descending order
        limit: Max results to return

    Returns:
        Filtered and sorted packages
    """
    results = packages

    # Apply text search
    if text_query:
        results = search_packages(results, text_query)

    # Apply exact match filters
    if filters:
        results = filter_packages(results, **filters)

    # Apply range filters
    if range_filters:
        for field, range_spec in range_filters.items():
            min_val = range_spec.get("min")
            max_val = range_spec.get("max")
            results = filter_packages_by_range(results, field, min_val, max_val)

    # Apply keyword filters
    if keyword_filters:
        for field, keywords in keyword_filters.items():
            results = filter_packages_by_keyword(results, field, keywords)

    # Sort results
    if sort_by:
        results = sort_packages(results, sort_by, sort_descending)

    # Limit results
    if limit:
        results = results[:limit]

    return results


def get_package_summary(pkg: dict) -> str:
    """Generate a human-readable summary of a package."""
    lines = []

    if "id" in pkg:
        lines.append(f"ID: {pkg['id']}")

    if "name" in pkg:
        lines.append(f"Name: {pkg['name']}")

    if "category" in pkg:
        lines.append(f"Category: {pkg['category']}")

    if "price" in pkg:
        currency = pkg.get("currency", "LKR")
        lines.append(f"Price: {pkg['price']} {currency}")

    if "data" in pkg:
        lines.append(f"Data: {pkg['data']}")

    if "speed" in pkg:
        lines.append(f"Speed: {pkg['speed']}")

    if "validity" in pkg:
        lines.append(f"Validity: {pkg['validity']}")

    if "features" in pkg and pkg["features"]:
        features_str = ", ".join(pkg["features"])
        lines.append(f"Features: {features_str}")

    if "technology" in pkg:
        lines.append(f"Technology: {pkg['technology']}")

    return "\n".join(lines)


def format_package_list(packages: list[dict], include_fields: list[str] | None = None) -> str:
    """
    Format a list of packages as a readable table string.

    Args:
        packages: List of packages
        include_fields: Fields to include (default: id, name, price, category)

    Returns:
        Formatted table string
    """
    if not packages:
        return "No packages found."

    include_fields = include_fields or ["id", "name", "price", "category"]

    # Filter to fields that exist in at least one package
    available_fields = []
    for field in include_fields:
        if any(field in pkg for pkg in packages):
            available_fields.append(field)

    if not available_fields:
        return "No matching fields found."

    # Calculate column widths
    col_widths = {field: len(field) for field in available_fields}
    for pkg in packages:
        for field in available_fields:
            value = str(pkg.get(field, "N/A"))
            col_widths[field] = max(col_widths[field], len(value))

    # Build table
    lines = []
    header = " | ".join(field.ljust(col_widths[field]) for field in available_fields)
    lines.append(header)
    lines.append("-" * len(header))

    for pkg in packages:
        row = " | ".join(
            str(pkg.get(field, "N/A")).ljust(col_widths[field]) for field in available_fields
        )
        lines.append(row)

    return "\n".join(lines)
