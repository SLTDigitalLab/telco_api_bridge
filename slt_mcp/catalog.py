"""
Unified, normalised package catalog for the SLT MCP server.

Every entry across every catalog is guaranteed to have:
    id          — stable string identifier
    name        — human-readable name
    price       — representative LKR price (0 for rate-tables)
    catalog     — sub-catalog name ('postpaid', 'prepaid', 'addons',
                  'voice', 'vas', 'voice_charges', 'voice_vas')
    description — one-line summary (used as a search field)

All original domain-specific fields are preserved unchanged.
"""

import copy

from slt_mcp.packages import (
    fibre_call_charges,
    megaline_call_charges,
    slt_data_bundles,
    slt_play_configurations,
    slt_postpaid_packages,
    slt_prepaid_packages,
    slt_time_bands,
    slt_value_added_services,
    slt_voice_packages,
    slt_voice_vas,
    volte_call_charges,
)

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _norm(entry: dict, **overrides) -> dict:
    """Return a shallow copy of *entry* with *overrides* merged in."""
    out = copy.copy(entry)
    out.update(overrides)
    return out


def _voice_price(pkg: dict) -> float:
    """Pick the best representative price from a voice package entry."""
    for key in ("monthly_rental", "monthly_rental_customer_owned", "monthly_rental_slt_owned"):
        v = pkg.get(key)
        if v is not None and v > 0:
            return float(v)
    return 0.0


def _vas_price(svc: dict) -> float:
    """Representative price for a VAS / voice-VAS service."""
    pkgs = svc.get("packages", [])
    charges = svc.get("charges", {})

    # Try charges dict first (monthly_subscription, monthly_rental, etc.)
    for key in ("monthly_subscription", "monthly_rental", "call_charge_to_1225"):
        v = charges.get(key)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)

    # Minimum tier price from sub-packages list
    prices = [
        p.get("monthly_premium") or p.get("monthly_charge") or 0
        for p in pkgs
        if isinstance(p, dict)
    ]
    prices = [p for p in prices if p > 0]
    return float(min(prices)) if prices else 0.0


# ---------------------------------------------------------------------------
# per-catalog normalization
# ---------------------------------------------------------------------------


def _normalize_postpaid() -> list:
    out = []
    for p in slt_postpaid_packages:
        includes_str = ", ".join(p["includes"]) if p.get("includes") else ""
        desc = (
            f"{p.get('technology', 'Broadband')} postpaid – "
            f"{p.get('data', '?')} data"
            + (f" at {int(p['price'])} LKR/month" if p.get("price") else "")
            + (f", {p['speed']}" if p.get("speed") else "")
            + (f" | Includes: {includes_str}" if includes_str else "")
        )
        out.append(_norm(p, catalog="postpaid", description=desc))
    return out


def _normalize_prepaid() -> list:
    out = []
    for p in slt_prepaid_packages:
        desc = (
            f"4G LTE prepaid – {p.get('data_bundle', '?')} anytime data"
            f" at {int(p['price'])} LKR"
            f", valid {p.get('validity', '?')}"
        )
        # Expose data_bundle as 'data' so filter_packages_by_criteria(data=...) works,
        # and normalise technology to '4G' to match postpaid aliases.
        out.append(
            _norm(
                p, catalog="prepaid", description=desc, data=p.get("data_bundle"), technology="4G"
            )
        )
    return out


def _normalize_addons() -> list:
    out = []
    for p in slt_data_bundles:
        platforms = p.get("included_platforms", [])
        # Include all platforms in description so customers can search by app name
        plat_str = ", ".join(platforms) if platforms else ""
        desc = (
            f"{p['name']} add-on – {p.get('data_bundle', '?')} data"
            f" for {p.get('price', 0):.0f} LKR/{p.get('validity', '?')}"
            + (f" | Platforms: {plat_str}" if plat_str else "")
            + (f" | {p.get('eligibility', '')}" if p.get("eligibility") else "")
        )
        # Expose data_bundle as 'data' so filter_packages_by_criteria(data=...) works.
        out.append(_norm(p, catalog="addons", description=desc, data=p.get("data_bundle")))
    return out


def _normalize_voice() -> list:
    out = []
    for p in slt_voice_packages:
        price = _voice_price(p)
        bundle_str = ", ".join(p["bundle"]) if p.get("bundle") else ""
        desc = (
            f"{p.get('technology', '')} voice – {p['name']}"
            f" at {price:.0f} LKR/month"
            + (f" | {', '.join(p['features'][:2])}" if p.get("features") else "")
            + (f" | Bundle: {bundle_str}" if bundle_str else "")
        )
        out.append(_norm(p, price=price, catalog="voice", description=desc))
    return out


def _normalize_vas() -> list:
    out = []
    for i, svc in enumerate(slt_value_added_services, start=1):
        pkg_id = f"VAS_{i:03d}"
        name = svc.get("name", f"VAS Service {i}")
        price = _vas_price(svc)
        # Rich description: tier names, sub-package descriptions, and features all searchable
        tier_names = [p.get("tier", "") for p in svc.get("packages", []) if p.get("tier")]
        tier_descs = [
            p.get("description", "") for p in svc.get("packages", []) if p.get("description")
        ]
        feature_names = svc.get("features", [])
        extra = []
        if tier_names:
            extra.append("Tiers: " + ", ".join(tier_names))
        if tier_descs:
            extra.append(", ".join(tier_descs))
        if feature_names:
            extra.append(", ".join(feature_names[:3]))
        desc = (
            f"{name} – {svc.get('category', 'Value-Added Service')}"
            + (f" from {price:.0f} LKR/month" if price else "")
            + (f" | {svc.get('eligibility', '')}" if svc.get("eligibility") else "")
            + (f" | {' | '.join(extra)}" if extra else "")
        )
        out.append(_norm(svc, id=pkg_id, name=name, price=price, catalog="vas", description=desc))
    return out


def _normalize_voice_charges() -> list:
    sources = [
        ("Fibre", fibre_call_charges),
        ("Megaline", megaline_call_charges),
        ("VoLTE", volte_call_charges),
    ]
    out = []
    counter = 1
    for tech, entries in sources:
        for entry in entries:
            pkg_id = f"CHRG_{tech.upper()[:3]}_{counter:03d}"
            bundle = entry.get("bundle_type", "?")
            tier = entry.get("tier", "")
            name = f"{tech} {bundle}" + (f" – {tier}" if tier else "")
            # Use on-net active-hours rate as the representative "price"
            on_net = entry.get("on_net_rates", {})
            price = float(on_net.get("active_hours") or on_net.get("flat_rate") or 0)
            desc = f"{tech} call charges – {bundle} {tier} | On-net: {on_net}"
            out.append(
                _norm(
                    entry,
                    id=pkg_id,
                    name=name,
                    price=price,
                    catalog="voice_charges",
                    technology=tech,
                    description=desc,
                )
            )
            counter += 1
    return out


def _normalize_voice_vas() -> list:
    out = []
    for i, svc in enumerate(slt_voice_vas, start=1):
        pkg_id = f"VVAS_{i:03d}"
        name = svc.get("service_name", f"Voice VAS {i}")
        price = _vas_price(svc)
        platforms = svc.get("technology_availability", [])
        # Flatten included_features so service features are full-text searchable
        included = svc.get("included_features", [])
        feature_names = [
            f.get("feature", "") for f in included if isinstance(f, dict) and f.get("feature")
        ]
        desc = (
            f"{name} – {svc.get('category', 'Voice VAS')}"
            + (f" | Short code: {svc['short_code']}" if svc.get("short_code") else "")
            + (f" | {', '.join(platforms)}" if platforms else "")
            + (f" | Features: {', '.join(feature_names)}" if feature_names else "")
        )
        out.append(
            _norm(
                svc,
                id=pkg_id,
                name=name,
                price=price,
                catalog="voice_vas",
                description=desc,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Build catalogs
# ---------------------------------------------------------------------------

postpaid_catalog: list = _normalize_postpaid()
prepaid_catalog: list = _normalize_prepaid()
addons_catalog: list = _normalize_addons()
voice_catalog: list = _normalize_voice()
vas_catalog: list = _normalize_vas()
voice_charges_catalog: list = _normalize_voice_charges()
voice_vas_catalog: list = _normalize_voice_vas()

# Every package in one flat list — powers the "all" meta-catalog
all_packages: list = (
    postpaid_catalog
    + prepaid_catalog
    + addons_catalog
    + voice_catalog
    + vas_catalog
    + voice_charges_catalog
    + voice_vas_catalog
)

CATALOGS: dict[str, list] = {
    "postpaid": postpaid_catalog,
    "prepaid": prepaid_catalog,
    "addons": addons_catalog,
    "voice": voice_catalog,
    "vas": vas_catalog,
    "voice_charges": voice_charges_catalog,
    "voice_vas": voice_vas_catalog,
    # meta
    "all": all_packages,
}

CATALOG_ALIASES: dict[str, str] = {
    # broadband
    "ftth": "postpaid",
    "fibre": "postpaid",
    "fiber": "postpaid",
    "adsl": "postpaid",
    "hbb": "postpaid",
    "4g": "postpaid",
    "broadband": "postpaid",
    # prepaid
    "lte": "prepaid",
    "data": "prepaid",
    # add-ons
    "bundles": "addons",
    "addon": "addons",
    # voice
    "telephone": "voice",
    # charges
    "calls": "voice_charges",
    "call_charges": "voice_charges",
    "rates": "voice_charges",
    # VAS
    "services": "vas",
    "service": "vas",
    # everything
    "everything": "all",
}

CATALOG_DESCRIPTIONS: dict[str, str] = {
    "postpaid": "Postpaid broadband packages (Fibre, 4G, ADSL)",
    "prepaid": "4G LTE prepaid packages",
    "addons": "Data bundles and add-on packages",
    "voice": "Voice service packages (Fibre, Megaline, VoLTE)",
    "voice_charges": "Voice call charge rates (Fibre, Megaline, VoLTE)",
    "voice_vas": "Voice value-added services (e-Channelling, Caller Tunes, etc.)",
    "vas": "Broadband value-added services (Filmhall, Kaspersky, etc.)",
    "all": "All SLT packages across every catalog",
}


def get_catalog(name: str) -> list | None:
    """Return a catalog list by name or alias. Returns None if unknown."""
    if not name:
        return all_packages  # default to everything
    key = name.lower().strip()
    key = CATALOG_ALIASES.get(key, key)
    return CATALOGS.get(key)


def resolve_catalog_name(name: str) -> str:
    """Resolve an alias to its canonical catalog name."""
    if not name:
        return "all"
    key = name.lower().strip()
    return CATALOG_ALIASES.get(key, key)


# Static data (unchanged) re-exported for convenience
time_bands = slt_time_bands
play_configurations = slt_play_configurations
