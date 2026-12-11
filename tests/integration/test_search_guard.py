"""The search guard (D-123): a line the router read as a search, which the model read as chat or off-topic, is searched
instead when the user's files are genuinely about it. Lines that speak to Syami keep the model's reply; word overlap
alone is not evidence; nothing is recorded when the guard declines; only the search results are shown."""
import pytest

from syami.application.search import topic_evidence as T
from syami.application.search.execution import SearchCoordinator
from syami.application.search.planning import QueryPlanner
from syami.application.session.coordinator import Message, SearchOutcome
from tests.integration.test_interpreter import ScriptedLLM, out, session_with, turn
from tests.search_env import SearchEnv

# --- the evidence, with the real embedding model, against deliberately matching documents --------------------------

NOTES = {
    "Notes/presentation tips.txt": "Keep one clear idea per slide. Each slide carries a single message: a short title, "
                                   "large fonts, few words and one picture that supports the point.",
    "Notes/raft log replication.md": "Raft commits a log entry once a majority of servers have replicated it. Cluster "
                                     "membership changes safely through joint consensus before the new configuration.",
    "Notes/database indexes.txt": "Indexes make writes slower because every insert also updates the B-tree, while "
                                  "lookups become logarithmic instead of scanning the whole table.",
    "Notes/gym routine.txt": "Leg day routine: squats, lunges and deadlifts; track protein intake every day for muscle "
                             "growth and progressive overload.",
    "Notes/advance tax.txt": "Advance tax instalments are due on 15 June, 15 September, 15 December and 15 March. "
                             "Check the refund status on the income tax portal after processing.",
}
DECOYS = {  # share common words with an off-topic line, but are about something else
    "Admin/Delhi office meeting agenda tomorrow.txt": "Agenda for tomorrow's meeting at the Delhi office: budget "
                                                      "review, hiring plan, office move. Bring laptops.",
    "Admin/Capital expenditure plan France office.txt": "Capital expenditure plan for the France office: furniture, "
                                                        "laptops, network upgrade, depreciation schedule.",
    "Admin/Chess club tie-break rules.txt": "Tie-break rules for the chess club tournament: Buchholz, Sonneborn-Berger, "
                                            "then a blitz playoff.",
    "Admin/Internet bill October.txt": "Internet bill for October: 300 Mbps plan, GST, due date, autopay enabled.",
    "Admin/Sky broadband bill.txt": "Sky broadband bill for March. Monthly charge, router rental, late fee waived.",
    "Admin/Moon Palace restaurant receipt.txt": "Moon Palace restaurant receipt: two thalis, mango lassi, service charge.",
    "Admin/Amazon Prime membership India renewal.txt": "Prime membership renewal for India: annual plan, auto-renew "
                                                       "date, payment card ending 4421.",
    "Admin/Pasta shopping list.txt": "Shopping list: pasta, tomatoes, garlic, olive oil, basil, parmesan.",
    "Admin/Weekly status how it is going.txt": "Weekly status: how the project is going. Done: login page. Next: "
                                               "payments. Risks: none.",
}
KEPT = [  # searches the model read as off-topic in the latency audit (D-123), each with a note about it here
    "how to make each slide carry one clear idea",
    "how log entries get committed after a majority replicates and how cluster membership changes safely",
    "why database indexes make writes slower but lookups logarithmic",
    "where was that routine with squats and tracking protein for muscle growth",
    "when do i pay the advance tax instalments and how do i check my refund",
]
DECLINED = [  # genuine off-topic and chat lines; a decoy above shares their words
    "what is the capital of France?", "what's the weather in Delhi tomorrow?", "how to tie a tie",
    "how do I improve my internet speed?", "why is the sky blue?", "how far is the moon?",
    "who is the prime minister of India?", "how do I cook pasta al dente?", "hey there, how's it going?",
    "tell me a joke",
]


@pytest.fixture(scope="module")
def files(tmp_path_factory, embedder):
    root = tmp_path_factory.mktemp("guard")
    environment = SearchEnv(root / "files", root / "syami.db", embedder=embedder)
    for relative, text in {**NOTES, **DECOYS}.items():
        environment.write(relative, text)
    environment.index()
    return environment


def _evidence(files, line):
    search = SearchCoordinator(files.db, QueryPlanner(), embedder=files.embedder)
    return search.topic_evidence(line, search.search(line))


@pytest.mark.parametrize("line", KEPT)
def test_a_search_the_files_are_about_has_evidence(files, line):
    evidence = _evidence(files, line)
    assert evidence.matches, (line, evidence)


@pytest.mark.parametrize("line", DECLINED)
def test_word_overlap_with_unrelated_files_is_not_evidence(files, line):
    evidence = _evidence(files, line)
    assert not evidence.matches, (line, evidence)
    top = files.search(line).results
    assert top  # the decoys are found by their words: the evidence, not the word match, decides


# --- the session's guard, with a scripted model ----------------------------------------------------------------------

def _evidence_says(monkeypatch, matches: bool, calls: list | None = None):
    def fake(self, line, response):
        if calls is not None:
            calls.append(line)
        return T.TopicEvidence(0.8, 0.8, 1) if matches else T.TopicEvidence(0.2, 0.2, 1)

    monkeypatch.setattr(SearchCoordinator, "topic_evidence", fake)


def test_an_off_topic_reading_of_a_search_the_files_are_about_is_searched(db, folder, monkeypatch):
    _evidence_says(monkeypatch, True)
    session = session_with(ScriptedLLM(out("out_of_scope", reply="Use one idea per slide.")), db, folder)
    outcome = turn(session, "how to make each slide carry one clear idea")
    assert isinstance(outcome, SearchOutcome)  # only the results: the model's reply is not shown
    assert session.latest() is not None


def test_a_chat_reading_is_searched_too(db, folder, monkeypatch):
    _evidence_says(monkeypatch, True)
    session = session_with(ScriptedLLM(out("chat", reply="Nice topic!")), db, folder)
    assert isinstance(turn(session, "where was that kalman filter note?"), SearchOutcome)


def test_without_evidence_the_models_reading_stands_and_nothing_is_recorded(db, folder, monkeypatch):
    _evidence_says(monkeypatch, False)
    session = session_with(ScriptedLLM(out("out_of_scope", reply="Paris.")), db, folder)
    outcome = turn(session, "what is the capital of France?")
    assert isinstance(outcome, Message) and outcome.code == "out_of_scope"
    assert session.latest() is None  # the guard's own search leaves no result set behind


def test_a_line_that_speaks_to_syami_keeps_the_reply_without_a_search(db, folder, monkeypatch):
    calls: list = []
    _evidence_says(monkeypatch, True, calls)
    session = session_with(ScriptedLLM(out("chat", reply="I find your files."), out("out_of_scope", reply=None)),
                           db, folder)
    assert turn(session, "what can you do with kalman filter notes?").code == "chat_llm"
    assert turn(session, "syami, how far is the moon?").code == "out_of_scope"
    assert calls == []


def test_a_failing_check_keeps_the_models_reading(db, folder, monkeypatch):
    def broken(self, line, response):
        raise OSError("model missing")

    monkeypatch.setattr(SearchCoordinator, "topic_evidence", broken)
    session = session_with(ScriptedLLM(out("out_of_scope", reply="Paris.")), db, folder)
    assert turn(session, "what is the capital of France?").code == "out_of_scope"


def test_the_guard_never_touches_task_readings(db, folder, monkeypatch, tmp_path):
    # D-109's structural guard still decides task readings; the D-123 guard only sees chat and off-topic ones.
    calls: list = []
    _evidence_says(monkeypatch, True, calls)
    session = session_with(ScriptedLLM(out("task", task="recycle", search_text="larger than 5 MB")), db, folder)
    assert isinstance(turn(session, "which ones are larger than 5 MB?"), SearchOutcome)
    assert calls == []


@pytest.fixture
def db(tmp_path):
    return tmp_path / "syami_home" / "syami.db"


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    for name in ("kalman_filter_notes.txt", "slides_one_idea.txt", "trip_plan.txt"):
        (root / name).write_text(name, encoding="utf-8")
    return root


def test_a_status_question_shows_the_status_without_the_model(db, folder):
    llm = ScriptedLLM()  # no scripted output: any model call would fail the test
    session = session_with(llm, db, folder)
    from syami.application.session.coordinator import StatusOutcome

    assert isinstance(turn(session, "is indexing finished?"), StatusOutcome)
    assert llm.calls == []
