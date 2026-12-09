"""Optional AI mode: call any OpenAI-compatible chat completions API.

Set LLM_API_KEY (and optionally LLM_BASE_URL, LLM_MODEL) to enable it.
Without a key the chatbot runs fully offline on the FAQ search.
Uses only the standard library, so there is no extra dependency.
"""
import json
import os
import urllib.error
import urllib.request


def enabled():
    return bool(os.environ.get("LLM_API_KEY"))


def build_messages(business, faqs, history, question):
    context = "\n\n".join(f"Q: {f['question']}\nA: {f['answer']}" for f in faqs) or "(no matching FAQ)"
    system = (
        f"You are the friendly customer support assistant for {business}. "
        "Answer in 1-3 short sentences using ONLY the facts in the FAQ context below. "
        "If the answer is not in the context, say you are not sure and ask the customer to leave "
        "their name and phone or email so the team can follow up. Never invent prices or policies.\n\n"
        f"FAQ context:\n{context}"
    )
    messages = [{"role": "system", "content": system}]
    for role, text in history[-6:]:
        messages.append({"role": "user" if role == "user" else "assistant", "content": text})
    messages.append({"role": "user", "content": question})
    return messages


def chat(business, faqs, history, question, timeout=15):
    """Return the model's reply text, or None if the call fails (the app then falls back to FAQ mode)."""
    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    payload = {
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "messages": build_messages(business, faqs, history, question),
        "temperature": 0.2,
        "max_tokens": 200,
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
        return data["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None
