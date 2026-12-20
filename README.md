# SkillCheck

An AI study tool for exam season. Type a topic or upload your own book, get a quiz with open or
multiple-choice questions, and get each answer graded with a model answer, a tip and videos for what you missed.

I use it when I'm overwhelmed before exams and want to learn by being tested instead of rereading notes.

## Features

- **Quiz on any topic**: type what you're studying, optionally narrow the focus, and pick difficulty,
  length (up to 20) and language (English, Georgian, Portuguese, German, Spanish, French).
- **Study from your own book**: upload a PDF or notes to your private Library, pick a page range,
  and every question shows the page it comes from.
- **Mock exams from past papers**: upload photos of old tests (or a PDF), check the text Gemini read
  from them, and get new exams in the same style, theory only, with marks out of 20 and an optional timer.
- **Scan photos**: photos of book pages and scanned PDFs are read with Gemini, then reviewed by you.
- **Open, multiple choice or mixed**: choose the question type. Multiple choice is graded instantly
  without an AI call; open answers are graded by the AI.
- **Learn this**: every question you miss links to YouTube videos on that exact concept.
- **Open answers, fair grading**: every question comes with a reference answer and key points.
  The AI grades the whole quiz in one request with partial credit (full, half or no point),
  shows a model answer and what was missing, and gives one tip per question.
- **Practise my mistakes**: one click builds a new quiz that targets exactly the points you missed.
- **Dashboard**: average and best score, recent attempts, and the topics that need more practice.
- **Robust on free AI tiers**: Gemini by default, with automatic fallback to Groq if Gemini is busy.
  Empty answers are never sent to the AI and always score 0; instructions hidden in answers are ignored.
- **Clean, responsive UI** with a dark mode that follows your system setting.

## Tech stack

Python · Django 6 · OpenAI-compatible client for Gemini and Groq · pypdf · YouTube Data API · SQLite · HTML, CSS and vanilla JavaScript

## Run it locally

```sh
git clone https://github.com/melanoberidze12-spec/SkillCheck.git
cd SkillCheck
python -m venv venv
# Windows: venv\Scripts\activate    macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then add your free API key
python manage.py migrate
python manage.py runserver
```

Get a free key at [Google AI Studio](https://aistudio.google.com) (`AI_PROVIDER=gemini`)
or [Groq](https://console.groq.com) (`AI_PROVIDER=groq`).

Optional: add a free YouTube Data API v3 key (`YOUTUBE_API_KEY`) to show video titles under "Learn this".
Without it, the app links to a YouTube search for the concept.

## Security

- Secrets come from `.env`; debug is off unless you turn it on.
- Live-site settings: HTTPS redirect, secure cookies, HSTS, no framing, strict referrer policy.
- Login lockout after 5 wrong passwords (15 minutes), logout only by form (POST), safe redirects.
- Every quiz, attempt, book and past exam is checked against its owner; private by default when built from your files.
- Uploads are size-limited and checked by content (real PDF, real image); only extracted text is stored.
- Text from books, exams and answers is passed to the AI as data, never as instructions.
- An hourly AI limit per account protects the free API quota.
- Custom 400, 403, 404, 500 and expired-form pages (preview them at `/preview-error/404/` with DEBUG on).

## Tests

```sh
python manage.py test
```

The AI calls are mocked in tests, so they run without an API key.

## Roadmap

- Spaced-repetition reminders for weak topics
- Topic breakdown across past exams
- Grader accuracy evaluation against hand-graded answers

## Background

Started as a university team project; redesigned and rebuilt by me.
