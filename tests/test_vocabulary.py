from reqtool.vocabulary import FIELDS, check_expression


def test_known_fields_pass():
    assert check_expression('material.pct["zinc"] > 20 and not government_approval') == []


def test_lists_and_strings_pass():
    assert check_expression('["part", "material"]') == []
    assert check_expression('"Documented procedure: x"') == []


def test_allowed_function():
    assert check_expression('part.applied_stress > part.rated_stress * table("TABLE A-II")') == []


def test_unknown_field():
    errors = check_expression("material.zinc > 1")
    assert errors and "material.zinc" in errors[0]


def test_unknown_bare_name():
    assert check_expression("colour == 1")


def test_disallowed_call():
    assert check_expression('__import__("os")')


def test_syntax_error():
    assert check_expression("part.type ==")


def test_fields_from_models():
    assert "plating.thickness_uin" in FIELDS
    assert "government_approval" in FIELDS
