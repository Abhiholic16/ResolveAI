def test_service_reference_after_negative_symptom_is_distinct_from_fact_assertion():
    from app.applicability import asserted, named_service

    report = ["The screen shows no output in Harbor Planner."]
    assert not asserted("Harbor Planner", report)
    assert named_service("Harbor Planner", report)
    assert not named_service("Harbor Planner", ["The problem is not in Harbor Planner."])
    assert not named_service("Harbor Planner", ["I am not using Harbor Planner."])
    assert not asserted("output", report)
