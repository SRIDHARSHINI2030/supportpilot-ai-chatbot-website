import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("LLM_API_KEY", None)  # tests run in offline FAQ mode
from app import DEFAULT_FAQS, MATCH_THRESHOLD, create_app  # noqa: E402
from knowledge import FAQIndex  # noqa: E402

FAQS = [{"id": i, "category": c, "question": q, "answer": a, "keywords": k}
        for i, (c, q, a, k) in enumerate(DEFAULT_FAQS, start=1)]


@pytest.mark.parametrize("question, expected", [
    ("how much is a deep clean", "How much does home cleaning cost?"),
    ("my kitchen pipe is leaking, what do you charge", "What is your plumbing call-out fee?"),
    ("can I pay using UPI", "What payment methods do you accept?"),
    ("do you work on sunday night", "What are your working hours?"),
])
def test_search_finds_right_faq(question, expected):
    score, faq = FAQIndex(FAQS).search(question)[0]
    assert faq["question"] == expected and score >= MATCH_THRESHOLD


def test_search_unknown_topic_scores_low():
    hits = FAQIndex(FAQS).search("do you sell second hand cars")
    assert not hits or hits[0][0] < MATCH_THRESHOLD


@pytest.fixture
def client(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "t.db"), "TESTING": True, "SECRET_KEY": "test"})
    with app.app_context():
        app.init_db()
    c = app.test_client()
    with c.session_transaction() as s:
        s["csrf"] = "tok"
    return c


def chat(client, message, sid="s1"):
    return client.post("/api/chat", json={"session_id": sid, "message": message}, headers={"X-CSRF-Token": "tok"})


def test_chat_answers_from_faq(client):
    data = chat(client, "What are your prices for AC service?").get_json()
    assert data["source"] == "faq" and "$35" in data["reply"] and not data["lead_form"]


def test_chat_unknown_question_offers_lead_form(client):
    data = chat(client, "Do you repair cars?").get_json()
    assert data["source"] == "fallback" and data["lead_form"]


def test_lead_saved_and_visible_to_admin(client):
    res = client.post("/api/lead", json={"session_id": "s1", "name": "Ravi Kumar", "contact": "+91 98400 00000",
                                         "message": "car repair"}, headers={"X-CSRF-Token": "tok"})
    assert res.status_code == 200
    client.post("/admin/login", data={"csrf": "tok", "password": "admin123"})
    assert "Ravi Kumar" in client.get("/admin/leads").get_data(as_text=True)


def test_chat_requires_csrf(client):
    assert client.post("/api/chat", json={"session_id": "s1", "message": "hi"}).status_code == 400


def test_new_faq_is_used_immediately(client):
    client.post("/admin/login", data={"csrf": "tok", "password": "admin123"})
    client.post("/admin/faqs", data={"csrf": "tok", "category": "Services", "question": "Do you clean swimming pools?",
                                     "answer": "Yes, pool cleaning starts at $90.", "keywords": "pool swimming"})
    data = chat(client, "can you clean my swimming pool").get_json()
    assert data["source"] == "faq" and "$90" in data["reply"]
