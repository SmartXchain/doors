from django.test import SimpleTestCase

from translator.evaluate import evaluate, inputs_for, is_runnable


ZINC = ('rule("C.3.4.11",\n  applies_to = ["material"],\n'
        '  fail_if = material.pct["zinc"] > 20,\n  unless = government_approval)')
TABLE = 'rule("A.3.3.2",\n  fail_if = part.applied_stress > part.rated_stress * table("TABLE A-II"))'


class EvaluateTests(SimpleTestCase):
    def test_inputs_for_zinc(self):
        assert [(i.key, i.kind) for i in inputs_for(ZINC)] == [
            ("material.pct['zinc']", "number"), ("government_approval", "bool")]

    def test_zinc_fails_above_20(self):
        assert evaluate(ZINC, {"material.pct['zinc']": "25"}).outcome == "fail"

    def test_zinc_passes_at_20(self):
        assert evaluate(ZINC, {"material.pct['zinc']": "20"}).outcome == "pass"

    def test_unless_turns_fail_to_pass(self):
        assert evaluate(ZINC, {"material.pct['zinc']": "25", "government_approval": "on"}).outcome == "pass"

    def test_text_field_kind(self):
        assert inputs_for('rule("X", fail_if = part.type == "vacuum tube")')[0].kind == "text"

    def test_text_compare(self):
        code = 'rule("X", fail_if = part.type == "vacuum tube" or material.name == "vacuum tube")'
        assert evaluate(code, {"part.type": "vacuum tube", "material.name": "steel"}).outcome == "fail"
        assert evaluate(code, {"part.type": "resistor", "material.name": "steel"}).outcome == "pass"

    def test_table_input(self):
        keys = [(i.key, i.kind) for i in inputs_for(TABLE)]
        assert ("table('TABLE A-II')", "number") in keys
        vals = {"part.applied_stress": "10", "part.rated_stress": "12", "table('TABLE A-II')": "0.8"}
        assert evaluate(TABLE, vals).outcome == "fail"
        vals["part.applied_stress"] = "9"
        assert evaluate(TABLE, vals).outcome == "pass"

    def test_missing_value(self):
        r = evaluate(ZINC, {})
        assert r.outcome == "error" and "material.pct['zinc']" in r.detail

    def test_not_a_number(self):
        assert "must be a number" in evaluate(ZINC, {"material.pct['zinc']": "20%"}).detail

    def test_not_runnable(self):
        assert not is_runnable('manual("X")')
        assert not is_runnable('evidence("X", needs = "a")')
        assert not is_runnable("rule(")
        assert is_runnable(ZINC)

    def test_no_eval_of_calls(self):
        assert evaluate('rule("X", fail_if = __import__("os"))', {}).outcome == "error"

    def test_partial_note_comment_ok(self):
        code = ZINC[:-1] + "\n  # NOTE: 1 more requirement sentence(s) not translated\n)"
        assert evaluate(code, {"material.pct['zinc']": "30"}).outcome == "fail"

    def test_text_vs_number_is_error(self):
        assert evaluate('rule("X", fail_if = part.type > 3)', {"part.type": "abc"}).outcome == "error"

    def test_detail_explains(self):
        assert "material.pct['zinc'] > 20" in evaluate(ZINC, {"material.pct['zinc']": "25"}).detail

    def test_type_errors_are_error_results(self):
        for code in ('rule("X", fail_if = material.name in 5)', 'rule("X", fail_if = [1] < material.name)'):
            assert evaluate(code, {"material.name": "steel"}).outcome == "error"
