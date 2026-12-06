from reqtool.models import Requirement, Row, format_rows


def test_format_rows_groups_consecutive():
    assert format_rows([7102, 7103, 7104, 7110]) == "7102-7104;7110"
    assert format_rows([5]) == "5"


def test_format_rows_unsorted_and_empty():
    assert format_rows([3, 1, 2]) == "1-3"
    assert format_rows([]) == ""


def test_requirement_rows_and_text():
    r = Requirement(req_id="X.1", title="T",
                    lines=[Row(number=3, text="a"), Row(number=4, text="b")],
                    rationale=[Row(number=5, text="Rationale: c")])
    assert r.rows == [3, 4, 5]
    assert r.text == "a b"
