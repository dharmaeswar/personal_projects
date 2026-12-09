"""Tests for the SAP SuccessFactors HCM update (agent_engine/hcm.py).

Covers: chunking, routing, RAG retrieval/answers/refusals, grounding
verification, context engineering (templates + window budgets), the
state graph (nodes, trace, handoff), and the evaluation harness.
All deterministic, stdlib only, seeded data.
"""

from agent_engine.hcm import (
    SEEDED_EVAL_TASKS,
    ContextWindow,
    EvalTask,
    HcmHarness,
    HcmRagPipeline,
    HcmStateGraph,
    PromptTemplate,
    RagAnswer,
    chunk_document,
    demo_hcm_agent,
    estimate_tokens,
    route_stage,
)
from agent_engine.memory import SessionMemory

LEAVE_Q = "How many leave days do employees accrue per year?"
ONBOARD_Q = "When does onboarding start and how long does it run?"
OFFBOARD_Q = "What happens to system access on the last working day?"


# --- chunking ---------------------------------------------------------------

def test_chunking_keeps_sentences_whole_and_bounded():
    text = ("Onboarding starts on the hire date and runs for 30 days. "
            "The new hire completes identity verification in week one. "
            "The hiring manager assigns a buddy by day five. "
            "IT provisions a laptop before the first day.")
    chunks = chunk_document(text, max_words=14, overlap_words=3)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert len(chunk.split()) <= 14 + 3  # chunk + overlap carry-over
    # every sentence survives whole in some chunk
    for sentence in ("Onboarding starts on the hire date and runs for "
                     "30 days.", "IT provisions a laptop before the first day."):
        assert any(sentence in c for c in chunks)


def test_chunking_single_short_text_is_one_chunk():
    assert chunk_document("Short text here.", max_words=40) == ["Short text here."]


# --- routing ----------------------------------------------------------------

def test_route_stage_picks_specialist_roles():
    assert route_stage("How do I file a leave request?") == "leave"
    assert route_stage("When does onboarding start?") == "onboarding"
    assert route_stage("How does a promotion change the grade band?") == "promotion"
    assert route_stage("What happens on the last working day?") == "offboarding"
    assert route_stage("What are the performance review ratings?") == "review"


def test_route_stage_general_when_nothing_matches():
    assert route_stage("What is the weather today?") == "general"


# --- RAG pipeline -----------------------------------------------------------

def test_retrieval_returns_the_right_doc_first():
    pipeline = HcmRagPipeline()
    hits = pipeline.retrieve(LEAVE_Q, top_k=3)
    assert hits
    assert pipeline._chunk_doc[hits[0].document.doc_id] == "leave-policy"


def test_pipeline_chunks_all_corpus_docs():
    pipeline = HcmRagPipeline()
    assert pipeline.chunk_count() >= 10  # at least one chunk per doc


def test_answer_is_extractive_with_citations():
    pipeline = HcmRagPipeline()
    answer = pipeline.answer(LEAVE_Q)
    assert not answer.refused
    assert "leave-policy" in answer.cited_doc_ids
    assert "[leave-policy]" in answer.text
    assert "18 days" in answer.text
    assert answer.coverage >= 0.30


def test_answer_refuses_unsupported_questions():
    pipeline = HcmRagPipeline()
    answer = pipeline.answer("What stock price will SAP reach next quarter?")
    assert answer.refused
    assert answer.cited_doc_ids == []
    assert "cannot answer" in answer.text


def test_answer_refuses_questions_with_no_retrieval():
    pipeline = HcmRagPipeline()
    answer = pipeline.answer("How do I reset my personal email password?")
    assert answer.refused


def test_grounding_verification_scores_cited_docs():
    pipeline = HcmRagPipeline()
    answer = pipeline.answer(ONBOARD_Q)
    assert not answer.refused
    assert pipeline.verify(answer) == 1.0


def test_grounding_verification_catches_unsupported_citation():
    pipeline = HcmRagPipeline()
    fake = RagAnswer(question="x", text="zebra quantum banana",
                     cited_doc_ids=["leave-policy"], coverage=0.0)
    assert pipeline.verify(fake) == 0.0


def test_refusal_counts_as_grounded():
    pipeline = HcmRagPipeline()
    answer = pipeline.answer("What stock price will SAP reach next quarter?")
    assert pipeline.verify(answer) == 1.0


# --- context engineering ----------------------------------------------------

def test_prompt_template_renders_memory_and_retrieval():
    template = PromptTemplate(
        system="You are an HCM assistant.",
        role_instructions="Answer from retrieved context only.")
    rendered = template.render(
        "How many leave days?", memory_block="prior: asked about leave",
        retrieved_block="Employees accrue 18 days per year.")
    assert "You are an HCM assistant." in rendered
    assert "prior: asked about leave" in rendered
    assert "Employees accrue 18 days" in rendered
    assert "How many leave days?" in rendered
    assert "say so" in rendered  # refusal instruction is always present


def test_estimate_tokens_scales_with_words():
    assert estimate_tokens("one two three four") == 5  # 4 words * 1.3 -> 5
    assert estimate_tokens("one two") < estimate_tokens("one two three four five six")


def test_context_window_keeps_system_and_drops_oldest():
    window = ContextWindow(budget_tokens=30, system="SYSTEM PROMPT HERE")
    window.add("old block with several words in it for testing purposes here")
    window.add("new block with several words in it for testing purposes here")
    text, kept = window.build()
    assert text.startswith("SYSTEM PROMPT HERE")  # system is never dropped
    assert estimate_tokens(text) <= 30
    assert len(kept) <= 1  # budget forces the oldest block out


def test_context_window_keeps_everything_when_it_fits():
    window = ContextWindow(budget_tokens=1000, system="SYSTEM")
    window.add("short block one")
    window.add("short block two")
    _, kept = window.build()
    assert len(kept) == 2


# --- state graph ------------------------------------------------------------

def test_graph_runs_plan_retrieve_act_verify_answer():
    graph = HcmStateGraph()
    state = graph.run(LEAVE_Q)
    assert state.stage == "leave"
    assert state.role == "leave"
    assert state.answer is not None
    assert not state.answer.refused
    assert "18 days" in state.answer.text
    assert state.grounding == 1.0
    assert len(state.tool_calls) == 1
    assert state.tool_calls[0]["tool"] == "search_hcm_knowledge_base"
    trace = " ".join(state.trace)
    for node in ("plan", "retrieve", "act", "verify", "answer"):
        assert node in trace


def test_graph_refuses_unsupported_questions():
    state = HcmStateGraph().run("What stock price will SAP reach next quarter?")
    assert state.answer is not None
    assert state.answer.refused
    assert "grounding gate" in " ".join(state.trace)


def test_graph_accepts_session_memory():
    memory = SessionMemory(tenant_id="tenant-a")
    memory.remember("The employee asked about leave before.")
    state = HcmStateGraph().run(LEAVE_Q, memory=memory)
    assert state.answer is not None
    assert not state.answer.refused
    assert any("memory:" in t for t in state.trace)


def test_graph_handoff_moves_to_new_specialist_role():
    graph = HcmStateGraph()
    state = graph.run(LEAVE_Q)
    assert state.role == "leave"
    graph.handoff(state, "When does onboarding start?")
    assert state.role == "onboarding"
    assert state.handed_off_to == "onboarding"
    assert any("handoff: leave -> onboarding" in t for t in state.trace)


def test_demo_hcm_agent_runs_end_to_end():
    state = demo_hcm_agent(OFFBOARD_Q)
    assert state.answer is not None
    assert not state.answer.refused
    assert "offboarding" in state.answer.cited_doc_ids


# --- harness ----------------------------------------------------------------

def test_harness_scores_seeded_tasks():
    report = HcmHarness().evaluate()
    assert report.tasks == len(SEEDED_EVAL_TASKS) == 8
    assert report.grounded == 6  # all six answerable tasks cite the right doc
    assert report.correct_refusals == 2
    assert report.wrong_refusals == 0
    assert report.mean_grounding == 1.0
    assert report.tool_calls == 8
    assert all(d["ok"] for d in report.details)


def test_harness_reports_a_wrong_answer_honestly():
    tasks = [EvalTask("How many leave days do employees accrue per year?",
                      ["offboarding"])]  # wrong expected doc on purpose
    report = HcmHarness().evaluate(tasks)
    assert report.grounded == 0
    assert report.details[0]["ok"] is False
