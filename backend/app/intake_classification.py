"""Categorize the reported IT domain without deciding whether a procedure applies."""

from app.applicability import named_approvals, named_service, reviewed_approvals

CATEGORY_ROUTES = {
    "connectivity": ("vpn_connectivity", "connectivity"),
    "identity_access": ("identity_access", "identity"),
    "email_collaboration": ("email_collaboration", "collaboration"),
    "software_apps": ("software_apps", "applications"),
}

# Generic domain language only. Terms such as "error", "connection", "screen",
# and "portal" alone do not distinguish one support domain from another.
DOMAIN_TERMS = {
    "connectivity": ("vpn", "virtual private network", "wi-fi", "wifi", "wireless network",
                     "ethernet", "network connection", "internet connection", "network access"),
    "identity_access": ("single sign-on", "single sign on", "mfa", "multi-factor authentication",
                        "password reset", "account locked", "sign-in", "sign in", "login",
                        "log in", "permission denied", "access denied", "authentication"),
    "email_collaboration": ("email", "mailbox", "inbox", "shared calendar", "meeting invite",
                            "video meeting", "team chat", "shared channel"),
    "software_apps": ("software", "software editor", "application crash", "app crashes",
                      "spreadsheet", "document editor", "file export", "print preview"),
}


def domain_from_report(report):
    domains = {
        domain for domain, terms in DOMAIN_TERMS.items()
        if any(named_service(term, [report]) for term in terms)
    }
    return next(iter(domains)) if len(domains) == 1 else None


def intake_category(db, scope, report):
    # A named, currently visible service can supply context even when its
    # approved procedures disagree or their preconditions are missing.
    domains = {row.category for row, _ in named_approvals(reviewed_approvals(db, scope), [report])}
    if domains:
        return CATEGORY_ROUTES[next(iter(domains))][0] if len(domains) == 1 else None
    domain = domain_from_report(report)
    return CATEGORY_ROUTES[domain][0] if domain else None
