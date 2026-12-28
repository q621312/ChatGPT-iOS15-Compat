from scripts.audit_legacy_import_strength import summarize_records


def test_distinguishes_strong_and_weak_import_records_and_bind_sites():
    imports = [
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False, "symbol": "_financeStrong"},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": True, "symbol": "_financeWeak"},
        {"library": "/System/Library/Frameworks/ActivityKit.framework/ActivityKit", "weak_import": False, "symbol": "_activityStrong"},
    ]
    sites = [
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": True},
        {"library": "/System/Library/Frameworks/ActivityKit.framework/ActivityKit", "weak_import": False},
    ]

    result = summarize_records(imports, sites)
    finance = result["FinanceKit"]
    assert finance["missing_on_ios16_2"] is True
    assert finance["strong_import_records"] == 1
    assert finance["weak_import_records"] == 1
    assert finance["strong_bind_sites"] == 2
    assert finance["weak_bind_sites"] == 1
    assert finance["sample_strong_symbols"] == ["_financeStrong"]
    assert finance["sample_weak_symbols"] == ["_financeWeak"]


def test_ios15_has_additional_missing_frameworks():
    result = summarize_records(
        [{"library": "AppIntents", "weak_import": False, "symbol": "_intent"}],
        [],
    )
    assert result["AppIntents"]["missing_on_ios15"] is True
    assert result["AppIntents"]["missing_on_ios16_2"] is False


def test_ignores_unrelated_frameworks():
    result = summarize_records(
        [{"library": "UIKit", "weak_import": False, "symbol": "_UIView"}],
        [],
    )
    assert result == {}
