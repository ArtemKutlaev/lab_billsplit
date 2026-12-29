import importlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
BILLSPLIT = BASE_DIR / "billsplit.py"


def load_billsplit():
    return importlib.import_module("billsplit")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(BILLSPLIT), *[str(arg) for arg in args]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(BASE_DIR),
    )


class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_billsplit()

    def test_parse_amount_returns_exact_integer_kopecks(self):
        cases = {
            "0.01": 1,
            "1.5": 150,
            "10.10": 1010,
            "0.29": 29,
            "100.00": 10000,
            "1": 100,
            "250": 25000,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                value = self.mod.parse_amount(raw)
                self.assertEqual(value, expected)
                self.assertIsInstance(value, int)

    def test_parse_amount_rejects_invalid_values(self):
        invalid = [
            "",
            "0",
            "0.00",
            "-1.00",
            "abc",
            "1,00",
            "1.234",
            "1.2.3",
            "1.",
            ".5",
            "1e2",
        ]
        for raw in invalid:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    self.mod.parse_amount(raw)

    def test_parse_amount_accepts_leading_zeros_but_rejects_zero(self):
        self.assertEqual(self.mod.parse_amount("001.50"), 150)
        self.assertEqual(self.mod.parse_amount("00.01"), 1)
        self.assertEqual(self.mod.parse_amount("001"), 100)
        with self.assertRaises(ValueError):
            self.mod.parse_amount("000.00")
        with self.assertRaises(ValueError):
            self.mod.parse_amount("000")

    def test_parse_amount_and_parser_reject_spaces_around_amount(self):
        for raw in (" 10.00", "10.00 ", " 10.00 "):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    self.mod.parse_amount(raw)

        records, bad_lines = self.mod.parse_expenses(["  Аня  ; 10.00 ;обед"])
        self.assertEqual(records, [])
        self.assertEqual(bad_lines, [1])

    def test_parse_expenses_ignores_blanks_comments_and_trims_only_name(self):
        lines = [
            "# комментарий",
            "",
            "   ",
            "  Аня  ;100.00;обед",
            "аня;50.5;",
            "Боря;0.01;описание; с точкой с запятой\n",
            "Вова;2.00;кино\r\n",
        ]

        records, bad_lines = self.mod.parse_expenses(lines)

        self.assertEqual(bad_lines, [])
        self.assertEqual(
            [(record[0], record[1]) for record in records],
            [("Аня", 10000), ("аня", 5050), ("Боря", 1), ("Вова", 200)],
        )
        self.assertEqual(records[0][2], "обед")
        self.assertEqual(records[1][2], "")
        self.assertEqual(records[2][2], "описание; с точкой с запятой")
        self.assertEqual(records[3][2], "кино")

    def test_parse_expenses_returns_one_based_numbers_of_bad_lines(self):
        lines = [
            "# комментарий",
            "Аня;100.00;обед",
            "",
            "Боря;abc;такси",
            "Вова;-1.00;кино",
            "Гриша;50.00;чай",
            "  ;10.00;без имени",
            "Даша;10.00",
            "Егор;1.234;много",
            "Женя;0.00;ноль",
        ]

        records, bad_lines = self.mod.parse_expenses(lines)

        self.assertEqual([record[0] for record in records], ["Аня", "Гриша"])
        self.assertEqual(bad_lines, [4, 5, 7, 8, 9, 10])

    def test_name_case_is_significant(self):
        records, bad_lines = self.mod.parse_expenses(
            ["Аня;10.00;", "аня;20.00;"]
        )

        self.assertEqual(bad_lines, [])
        self.assertEqual([record[0] for record in records], ["Аня", "аня"])


class BalanceTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_billsplit()

    def test_control_case_100_on_three_people(self):
        expenses = [
            ("Аня", 9800, "обед"),
            ("Боря", 100, "такси"),
            ("Вова", 100, "кино"),
        ]

        balances = self.mod.calculate_balances(expenses)

        # Доли по алфавиту: Аня 33.34, Боря 33.33, Вова 33.33.
        self.assertEqual(balances, {"Аня": 6466, "Боря": -3233, "Вова": -3233})
        self.assertTrue(all(isinstance(value, int) for value in balances.values()))
        self.assertEqual(sum(balances.values()), 0)

    def test_remainder_goes_to_first_participants_alphabetically(self):
        expenses = [
            ("Яна", 101, ""),
            ("Боря", 100, ""),
            ("Аня", 100, ""),
        ]

        balances = self.mod.calculate_balances(expenses)

        self.assertEqual(balances, {"Аня": -1, "Боря": 0, "Яна": 1})
        self.assertEqual(sum(balances.values()), 0)

    def test_two_kopeck_remainder_goes_to_two_first_alphabetically(self):
        expenses = [
            ("Вова", 102, ""),
            ("Боря", 100, ""),
            ("Аня", 100, ""),
        ]

        balances = self.mod.calculate_balances(expenses)

        self.assertEqual(balances, {"Аня": -1, "Боря": -1, "Вова": 2})
        self.assertEqual(sum(balances.values()), 0)

    def test_repeated_records_of_same_participant_are_summed(self):
        expenses = [
            ("Аня", 1000, ""),
            ("Аня", 2000, ""),
            ("Боря", 3000, ""),
        ]

        balances = self.mod.calculate_balances(expenses)

        self.assertEqual(balances, {"Аня": 0, "Боря": 0})
        self.assertEqual(sum(balances.values()), 0)

    def test_case_sensitive_names_are_different_participants(self):
        expenses = [("Аня", 1000, ""), ("аня", 2000, "")]

        balances = self.mod.calculate_balances(expenses)

        self.assertEqual(balances, {"Аня": -500, "аня": 500})
        self.assertEqual(sum(balances.values()), 0)

    def test_ten_plus_twenty_kopecks_is_exact_without_float_errors(self):
        expenses = [("Аня", 10, ""), ("Боря", 20, "")]

        balances = self.mod.calculate_balances(expenses)

        self.assertEqual(balances, {"Аня": -5, "Боря": 5})
        self.assertEqual(sum(balances.values()), 0)

    def test_single_participant_has_zero_balance(self):
        balances = self.mod.calculate_balances([("Аня", 12345, "обед")])

        self.assertEqual(balances, {"Аня": 0})
        self.assertEqual(sum(balances.values()), 0)


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_billsplit()

    def test_no_debts_returns_empty_list(self):
        self.assertEqual(self.mod.settle_debts({}), [])
        self.assertEqual(self.mod.settle_debts({"Аня": 0}), [])
        self.assertEqual(self.mod.settle_debts({"Аня": 0, "Боря": 0}), [])

    def test_greedy_largest_debtor_to_largest_creditor(self):
        balances = {"Аня": -500, "Боря": -100, "Вова": 400, "Гриша": 200}

        transfers = self.mod.settle_debts(balances)

        self.assertEqual(
            transfers,
            [
                ("Аня", "Вова", 400),
                ("Аня", "Гриша", 100),
                ("Боря", "Гриша", 100),
            ],
        )
        self.assertTrue(
            all(isinstance(amount, int) for _, _, amount in transfers)
        )

    def test_transfers_are_sorted_by_payer_then_recipient(self):
        balances = {"Аня": -300, "Яна": 200, "Боря": 100}

        transfers = self.mod.settle_debts(balances)

        self.assertEqual(
            transfers,
            [
                ("Аня", "Боря", 100),
                ("Аня", "Яна", 200),
            ],
        )


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.dir = Path(self.tmp_dir.name)

    def make_file(self, content, name="expenses.txt", encoding="utf-8"):
        path = self.dir / name
        path.write_text(content, encoding=encoding)
        return path

    def assert_cli_error(self, result):
        self.assertEqual(
            result.returncode,
            1,
            msg=f"stderr={result.stderr!r}, stdout={result.stdout!r}",
        )
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Traceback", result.stdout)

    def test_help_exits_zero(self):
        result = run_cli("--help")

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("usage", result.stdout.lower())
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Traceback", result.stdout)

    def test_no_arguments_is_error_with_code_1(self):
        result = run_cli()

        self.assert_cli_error(result)

    def test_extra_argument_is_error_with_code_1(self):
        path = self.make_file("Аня;100.00;обед\n")

        result = run_cli(path, "лишний-аргумент")

        self.assert_cli_error(result)

    def test_unknown_option_is_error_with_code_1(self):
        result = run_cli("--неизвестная-опция")

        self.assert_cli_error(result)

    def test_missing_file_is_error_with_code_1(self):
        result = run_cli(self.dir / "нет-такого-файла.txt")

        self.assert_cli_error(result)

    def test_directory_instead_of_file_is_error_with_code_1(self):
        result = run_cli(self.dir)

        self.assert_cli_error(result)

    def test_invalid_utf8_file_is_error_with_code_1(self):
        path = self.dir / "bad-utf8.txt"
        path.write_bytes(b"\xff\xfe\x00bad")

        result = run_cli(path)

        self.assert_cli_error(result)

    def test_empty_file_is_error_with_code_1(self):
        path = self.make_file("")

        result = run_cli(path)

        self.assert_cli_error(result)

    def test_no_valid_records_is_error_and_reports_warning(self):
        path = self.make_file("# комментарий\n\nАня;abc;обед\n")

        result = run_cli(path)

        self.assert_cli_error(result)
        self.assertIn("WARNING: строка 3.", result.stderr)

    def test_single_participant_prints_no_transfers_required(self):
        path = self.make_file("Аня;100.00;обед\n")

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(result.stdout, "Переводы не требуются.\n")
        self.assertNotIn("->", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_integer_amount_is_accepted_by_cli(self):
        path = self.make_file("Аня;250;Такси\n")

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(result.stdout, "Переводы не требуются.\n")
        self.assertEqual(result.stderr, "")

    def test_equal_expenses_have_no_debts(self):
        path = self.make_file("Аня;50.00;\nБоря;50.00;\n")

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Переводы не требуются", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_single_transfer_is_printed_in_kopecks(self):
        path = self.make_file("Аня;30.00;обед\nБоря;10.00;такси\n")

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(lines, ["Боря -> Аня: 10.00"])
        self.assertEqual(result.stderr, "")

    def test_control_case_100_on_three_people_cli(self):
        path = self.make_file(
            "Аня;98.00;обед\n"
            "Боря;1.00;такси\n"
            "Вова;1.00;кино\n"
        )

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(
            lines,
            [
                "Боря -> Аня: 32.33",
                "Вова -> Аня: 32.33",
            ],
        )
        self.assertEqual(result.stderr, "")

    def test_bad_lines_are_skipped_with_warnings_to_stderr(self):
        path = self.make_file(
            "# заголовок\n"
            "Аня;30.00;обед\n"
            "Боря;abc;такси\n"
            "\n"
            "Вова;0.00;кино\n"
            "Боря;10.00;такси\n"
        )

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(
            re.findall(r"WARNING: строка (\d+)\.", result.stderr),
            ["3", "5"],
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("WARNING", result.stdout)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(lines, ["Боря -> Аня: 10.00"])

    def test_cli_handles_case_sensitive_names(self):
        path = self.make_file("Аня;10.00;\nаня;20.00;\n")

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(lines, ["Аня -> аня: 5.00"])

    def test_cli_transfers_are_sorted_by_payer_then_recipient(self):
        path = self.make_file(
            "Аня;7.00;\n"
            "Яна;12.00;\n"
            "Боря;11.00;\n"
        )

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(
            lines,
            [
                "Аня -> Боря: 1.00",
                "Аня -> Яна: 2.00",
            ],
        )

    def test_source_file_is_not_modified(self):
        path = self.make_file("Аня;30.00;обед\nБоря;10.00;такси\n")
        before = path.read_bytes()

        result = run_cli(path)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
