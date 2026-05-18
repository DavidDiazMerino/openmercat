from openmercat.valuation.curated import CURATED_TEMPLATES, curated_template_needs_upsert


def test_curated_template_needs_upsert_when_missing() -> None:
    assert curated_template_needs_upsert(CURATED_TEMPLATES[0], None) is True


def test_curated_template_skips_unchanged_row() -> None:
    template = CURATED_TEMPLATES[0]
    row = {
        "name": template.name,
        "description": template.description,
        "position": template.position,
        "weights": template.weights,
        "filters": template.filters,
        "is_public": True,
        "is_curated": True,
    }

    assert curated_template_needs_upsert(template, row) is False


def test_curated_template_needs_upsert_when_weights_change() -> None:
    template = CURATED_TEMPLATES[0]
    row = {
        "name": template.name,
        "description": template.description,
        "position": template.position,
        "weights": {"minutes": 1.0},
        "filters": template.filters,
        "is_public": True,
        "is_curated": True,
    }

    assert curated_template_needs_upsert(template, row) is True
