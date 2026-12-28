import pytest

from syami.application.session.pointing import points_here, whole_workspace, without_pointing


@pytest.mark.parametrize("text, left", [
    ("largest file here", "largest file"), ("which of these mention bayes", "bayes"), ("only the pdfs from these", "only the pdfs"),
    ("which of them are pdfs", "which are pdfs"), ("what is the largest of these", "what is the largest"), ("show the pdfs in this list", "show the pdfs"),
    ("find bayes in these files", "find bayes"), ("which of the attached files talk about entropy", "entropy"),
    ("any of these 87 about physics", "physics"), ("filter these to pdfs", "pdfs"), ("oldest in the results", "oldest"),
])
def test_a_line_that_points(text, left):
    assert points_here(text) and without_pointing(text) == left


@pytest.mark.parametrize("text", ["find my resume", "notes about those graphs", "in those days diary", "here comes the sun lyrics", "show only pdfs",
                                  "list of these theorems proofs", "the report with those numbers", "largest of all my files"])
def test_a_new_search_does_not_point(text):
    assert not points_here(text)


@pytest.mark.parametrize("text, left", [("keep only pdfs", "pdfs"), ("filter pdfs", "pdfs"), ("which mention bayes", "bayes"), ("show only pdfs", "show only pdfs"),
                                        ("the ones about bayes", "bayes"), ("resume", "resume"), ("filter design notes", "design notes")])
def test_what_is_left_to_look_for_in_given_files(text, left):
    assert without_pointing(text) == left


def test_the_whole_workspace_in_words():
    assert whole_workspace("find it in the whole workspace") and whole_workspace("search everywhere") and not whole_workspace("find the pdfs")
