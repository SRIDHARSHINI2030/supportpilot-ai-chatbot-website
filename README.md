# SupportPilot - business website with a support chatbot

A small-business website (a home services company in the demo) with a chat bubble that answers customer questions. It answers from the business's own FAQ list, and when it doesn't know something it asks for the visitor's name and phone or email so the team can call back. The owner gets an admin panel with the conversations, the questions the bot couldn't answer, and the leads.

It runs without any paid API. If you add an API key for an OpenAI-compatible model, the bot writes its answers with the model, using only the matching FAQ entries as its source.

Stack: Python, Flask, SQLite, HTML/CSS and plain JavaScript.

![Chat widget](screenshots/2-chatbot.png)

## What it does

Website:
- landing page with services, steps and popular questions
- chat bubble on the corner of the page with suggested questions
- finds the closest FAQ to what the customer typed (TF-IDF search, written in plain Python)
- handles "hi" and "thanks"
- if it can't find a good match, it shows a small call-back form and saves the lead

Admin panel (`/admin`):
- number of conversations, how many questions the bot answered, new leads
- recent messages, with the FAQ that each answer came from
- list of questions the bot couldn't answer, each with an "Add FAQ" link, so the FAQ list keeps growing
- add, edit and delete FAQs (the bot uses changes straight away)
- leads list with status (new, contacted, closed) and CSV export

Optional AI answers:
- set `LLM_API_KEY` (plus `LLM_BASE_URL` and `LLM_MODEL` if you're not using the defaults)
- the top FAQ matches are sent along with the question, and the model is told to only use those
- if the API call fails, it goes back to normal FAQ answers

| Website | Lead saved | Admin | FAQs |
|---|---|---|---|
| ![Home](screenshots/1-home.png) | ![Lead](screenshots/3-lead-captured.png) | ![Dashboard](screenshots/4-admin-dashboard.png) | ![FAQs](screenshots/5-knowledge-base.png) |

## Running it

```bash
pip install -r requirements.txt
flask --app app init-db --demo
flask --app app run
```

Open http://127.0.0.1:5000 and click the chat bubble. The admin login is at `/admin/login`, default password `admin123` (change it with `ADMIN_PASSWORD`).

`--demo` loads 12 FAQs, a few sample chats and two leads.

For AI answers:

```bash
export LLM_API_KEY=your-key
export LLM_MODEL=gpt-4o-mini
export LLM_BASE_URL=https://api.openai.com/v1
```

Tests:

```bash
python -m pytest -q
```

## Files

```
app.py          routes, chat logic, admin pages
knowledge.py    FAQ search
llm.py          optional API call (standard library only)
schema.sql      tables for faqs, messages and leads
templates/      website, chat widget and admin pages
static/         CSS and the chat widget script
tests/          pytest tests
```

## Ideas for later

- WhatsApp or Messenger version of the same bot
- email the owner when a new lead comes in
- upload a PDF or web page and turn it into FAQs automatically

GreenLeaf Home Services is a made-up business for the demo. The prices, names and chats in the sample data are made up too.
