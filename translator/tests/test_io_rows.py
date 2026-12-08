
from translator.io_csv import read_rows
from translator.records import Row
from translator.tests.support import FIXTURES, TempDirTestCase


class IoRowsTests(TempDirTestCase):
    def test_reads_utf8_bom(self):
        p = self.tmp_path / "a.csv"
        p.write_bytes("Row,Text\n1,Hello\n".encode("utf-8-sig"))
        assert read_rows(p) == [Row(number=1, text="Hello")]

    def test_reads_cp1252(self):
        p = self.tmp_path / "a.csv"
        p.write_bytes(b"1,Caf\xe9 \x93quoted\x94\n")
        assert read_rows(p) == [Row(number=1, text="Café “quoted”")]

    def test_skips_blank_text_and_ignores_extra_columns(self):
        p = self.tmp_path / "a.csv"
        p.write_text("1,,x\n2,abc,y\n", encoding="utf-8")
        assert read_rows(p) == [Row(number=2, text="abc")]

    def test_bad_row_number_names_line(self):
        p = self.tmp_path / "a.csv"
        p.write_text("Row,Text\n1,ok\nabc,text\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "line 3"):
            read_rows(p)

    def test_fixture_loads(self):
        rows = read_rows(FIXTURES / "mil_sample.csv")
        assert rows[0].number == 536
