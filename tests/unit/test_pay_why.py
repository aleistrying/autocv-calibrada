"""The pay suggestion's reason line says "Median" only when there are at least three jobs behind it."""
from backend.app.services.preferences_suggest import _pay_why


def test_one_job_is_not_a_median():
    assert _pay_why(1, "in Toronto") == "Pay of the one job like yours in Toronto."


def test_two_jobs_are_an_average():
    assert _pay_why(2, "in Toronto") == "Average pay of the 2 jobs like yours in Toronto."


def test_three_or_more_is_a_median():
    assert _pay_why(7, "in all cities") == "Median pay of 7 jobs like yours in all cities."
