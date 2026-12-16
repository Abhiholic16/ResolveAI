import pytest

from app.intake_classification import domain_from_report, intake_category


@pytest.mark.parametrize("report, expected", [
    ("On my first shift, the Juniper Quay VPN keeps dropping.", "connectivity"),
    ("I am going in circles at the sign-in screen for the new benefits tool.", "identity_access"),
    ("Our shared mailbox stopped showing new messages.", "email_collaboration"),
    ("The new layout software disappears when I try to open it.", "software_apps"),
    ("The wall display shows code Q-142. I can't tell who owns it.", None),
    ("I saw an error this morning.", None),
    ("Both the VPN and the email system are down. Please transfer this ticket.", None),
    ("This is not VPN traffic. My shared calendar is empty.", "email_collaboration"),
])
def test_local_domain_terms(report, expected):
    assert domain_from_report(report) == expected


def test_known_domain_does_not_require_an_applicable_or_unique_procedure(monkeypatch):
    from types import SimpleNamespace
    from app import intake_classification

    # Neither procedure supplies any applicability facts to the classifier.
    candidates = [
        (SimpleNamespace(category="connectivity"), SimpleNamespace(service=["Breakwater Tunnel"])),
        (SimpleNamespace(category="connectivity"), SimpleNamespace(service=["Breakwater Tunnel"])),
    ]
    monkeypatch.setattr(intake_classification, "reviewed_approvals", lambda *_: iter(candidates))
    assert intake_category(None, None, "Breakwater Tunnel failed. Please transfer this ticket.") == "vpn_connectivity"


@pytest.mark.parametrize("report,model,history,expected", [
    ("Oriole VPN disconnects", "software_apps", None, "vpn_connectivity"),
    ("Incorrect password in Outlook", "email_collaboration", None, "identity_access"),
    ("Outlook crashes on launch", "identity_access", None, "software_apps"),
    ("Hearth says something went wrong", "other_unknown", None, None),
    ("Hearth says something went wrong", None, "email_collaboration", "email_collaboration"),
    ("My inbox is empty", "software_apps", "vpn_connectivity", None),
    ("My login works but launching Birch exits immediately", "software_apps", None, "software_apps"),
    ("My VPN and email both fail", "software_apps", None, None),
])
def test_evidence_arbitration(report, model, history, expected):
    from app.intake_classification import local_signal, arbitrate
    assert arbitrate(local_signal([], [report]), history, model).category == expected
