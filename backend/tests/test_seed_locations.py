from scripts.seed_locations import build_location_rows


def test_build_location_rows_creates_country_state_city_levels() -> None:
    sample = [
        {
            "name": "India",
            "states": [
                {
                    "name": "Karnataka",
                    "cities": [
                        {"name": "Bengaluru"},
                        {"name": "Bengaluru"},  # duplicate city should be deduped
                    ],
                }
            ],
        }
    ]

    rows = build_location_rows(sample)
    tuples = {(r["country"], r["state"], r["city"]) for r in rows}

    assert tuples == {
        ("India", None, None),
        ("India", "Karnataka", None),
        ("India", "Karnataka", "Bengaluru"),
    }
