"""Spaces, punctuation, capitals and digits don't decide whether a name matches (2026-12-28). General rules, invented names."""
import pytest

from syami.application.search.names import FOLDER_LIFT, NAME_LIFT, lift, match_names, pieces, words_of


def found(query, *names, folder=""):
    made = match_names([(i, name, folder) for i, name in enumerate(names)], query)
    return [names[i] for i in sorted(made, key=lambda i: -made[i].score)]


def test_a_name_is_cut_at_separators_capitals_and_digits():
    assert pieces("WaterQuality2023_v02.pdf") == ["water", "quality", "2023", "v", "2", "pdf"]
    assert pieces("PDFReader-HTMLFile.txt") == ["pdf", "reader", "html", "file", "txt"]
    assert pieces("Résumé über.docx") == ["resume", "uber", "docx"]


@pytest.mark.parametrize("query, name", [
    ("wind turbine", "windturbine_blade-loads.txt"), ("windturbine", "Wind Turbine loads.txt"), ("wind turbines", "WindTurbine.txt"),
    ("pay slip june", "payslipJune.pdf"), ("cs 301 lecture 7", "CS301_Lecture07_Heaps.txt"), ("cs301 heaps", "CS301_Lecture07_Heaps.txt"),
    ("solar panel 14 report 22", "solarpanel14-report22.pdf"), ("q1 budget", "budget-2025Q1final.xlsx"), ("resume", "Résumé 2024.docx"),
])
def test_split_and_joined_words_find_each_other(query, name):
    match = match_names([(1, name, ""), (2, "holiday photos.txt", "")], query)
    assert set(match) == {1} and match[1].in_name == {stem for _, stem in words_of(query)}


def test_short_pieces_do_not_match_in_the_middle_of_a_word():
    assert not found("art", "party.txt") and not found("12", "2012.txt") and not found("port", "report.txt")


def test_rare_words_count_more_than_common_ones():
    assert found("glacier report", "report a.txt", "report b.txt", "report c.txt", "glacier.txt")[0] == "glacier.txt"


def test_a_folder_counts_for_its_files_and_less_than_their_own_name():
    made = match_names([(1, "asha.pdf", "\\Resumes"), (2, "my resume.pdf", "\\Stuff"), (3, "x.pdf", "\\New folder")], "resume")
    assert set(made) == {1, 2} and made[2].score > made[1].score
    assert made[1].folder == "Resumes" and lift(made[1], {"resum"}) == FOLDER_LIFT and lift(made[2], {"resum"}) == NAME_LIFT


def test_part_of_a_folders_word_is_nothing():
    assert not match_names([(1, "a.txt", "\\Party photos")], "part")


def test_one_common_word_gets_no_extra_vote():
    made = match_names([(1, "database notes.txt", "")], "caching database reads")
    assert not made or lift(made[1], {stem for _, stem in words_of("caching database reads")}) == 0.0
