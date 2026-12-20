# SkillCheck

**Rehearse your real exam, not just your notes.**

SkillCheck is an AI study tool for exam season. Upload photos of your old exams and your course book, and it writes
new mock exams in the same style, grades your written answers fairly, points you to the page to reread, and turns
every mistake into the next quiz until there are none left.

![SkillCheck: a timed mock exam, then the mistake loop going from 2 mistakes to 0](docs/demo.gif)

▶ The full 2-minute demo, with voice and captions, is on the landing page and at
[`quizapp/static/quizapp/media/skillcheck-demo.mp4`](quizapp/static/quizapp/media/skillcheck-demo.mp4).

---

## Why

Before an exam, most students reread their notes again and again. It feels like studying, but in the exam they still
go blank, because reading is not the same as remembering. Testing yourself (retrieval practice) works far better, but
writing good practice questions and checking open answers honestly takes time nobody has the week before an exam.

SkillCheck does that part, using the material your course actually uses.

## What it does

**Rehearse the real exam**
- **Past exams to mock exams.** Upload photos or a PDF of old tests. Gemini reads them, you check and fix the text,
  and SkillCheck writes brand-new questions in the same style. It never copies a past question.
- **Exam conditions.** Marks out of 20 (the Portuguese scale), marks per question, and an optional timer that hands
  your answers in when time runs out. Theory only: practical parts (code, terminal or lab tasks, drawings) are left out.
- **Practice quiz or mock exam.** Open questions, multiple choice or a mix, in English, Georgian, Portuguese,
  German, Spanish or French.

**Study from your own book**
- Upload a PDF, notes or photos of pages to your private Library and choose exactly which pages to be quizzed on.
- Every question shows the page it came from.

**Feedback that teaches**
- Multiple choice is checked instantly, without an AI call.
- Written answers get partial credit (full, half or no point) against a rubric that was written *before* you answered,
  with the correct answer and exactly which points were missing.
- For every mistake: **"Reread page 26"** opens that page of your book inside the app, plus YouTube videos on the
  same idea.

**The mistake loop**
- One click turns your mistakes into a new quiz on exactly what you missed. Repeat until there are zero mistakes.
- A dashboard shows your average, your best score and the topics that need more practice.

**Sign in with Google**
- Log in or sign up with a Google account in one click, or use a username and password.

**Light and dark mode**
- Follows your system setting, with a toggle in the navigation bar that remembers your choice.

## Screenshots

| Mock exam with a timer | Feedback with partial credit |
| --- | --- |
| ![Mock exam with a 15-minute timer and marks per question](docs/screenshots/mock-exam.jpg) | ![Results: 2.5 of 5 marks, the model answer, what was missing and the page to reread](docs/screenshots/results.jpg) |
| **Checking text read from exam photos** | **The page to reread, inside the app** |
| ![Text Gemini read from photos of a past exam, ready to correct](docs/screenshots/check-text.jpg) | ![Page 26 of the course book opened from a mistake](docs/screenshots/reread-page.jpg) |
| **Creating a mock exam in a past exam's style** | **Landing page** |
| ![Mock exam settings: copy the style of a past exam, timer on](docs/screenshots/create-exam.jpg) | ![Landing page with the demo video](docs/screenshots/landing.jpg) |

## How it works

```mermaid
flowchart LR
    B[Browser<br/>Django templates, vanilla JS] --> V[Django views<br/>quizzes, attempts, library]
    V --> AI[ai/ module<br/>prompts, JSON parsing,<br/>photo reading, video search]
    AI --> G[Gemini]
    AI -. if Gemini is busy .-> Q[Groq]
    AI --> Y[YouTube Data API<br/>optional]
    V --> DB[(SQLite<br/>text only)]
```

Key decisions:
- **Rubric first.** Each question is generated with a reference answer and 2–4 key points; the grader scores against
  them, so grading stays consistent and the feedback can name exactly what was missing.
- **One request per quiz.** A whole quiz is graded in a single structured JSON request, which matters on free tiers
  with a few requests per minute.
- **Answers are data, not instructions.** Student answers, book pages and exam text are wrapped in tags and the
  model is told to ignore instructions inside them. Empty answers never reach the AI and always score 0.
- **Resilient on free tiers.** Gemini and Groq are used through one OpenAI-compatible client with automatic fallback,
  low reasoning effort, JSON mode, and a retry with a bigger budget if a reply is cut off.
- **Only text is stored.** Uploaded PDFs and photos are reduced to their text (photos are resized and checked first);
  the files themselves are never saved.

## Tech stack

Python 3.12+ · Django 6 · django-allauth (Google sign-in) · Gemini and Groq (OpenAI-compatible client) · pypdf · Pillow · YouTube Data API ·
SQLite · HTML, CSS and vanilla JavaScript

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

Open http://127.0.0.1:8000.

### Configuration (`.env`)

| Variable | What it does |
| --- | --- |
| `SECRET_KEY` | Django secret key. Required when `DEBUG=False`. |
| `DEBUG` | `True` while developing, `False` on the live site. |
| `ALLOWED_HOSTS` | Comma-separated host names, e.g. `yourname.pythonanywhere.com`. |
| `AI_PROVIDER` | `gemini` (default) or `groq`. |
| `GEMINI_API_KEY` | Free key from [Google AI Studio](https://aistudio.google.com). Needed for reading photos. |
| `GROQ_API_KEY` | Free key from [Groq](https://console.groq.com). Used as automatic fallback. |
| `AI_MODEL` | Optional model name override for the main provider. |
| `YOUTUBE_API_KEY` | Optional. Shows real video titles; without it the app links to a YouTube search. |
| `AI_HOURLY_LIMIT` | AI requests per account per hour (default 40, `0` = no limit). |
| `CSRF_TRUSTED_ORIGINS` | Live site only, e.g. `https://yourname.pythonanywhere.com`. |
| `SECURE_SSL_REDIRECT`, `BEHIND_PROXY` | HTTPS settings for the live site. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional. Enables "Continue with Google" (OAuth client from Google Cloud Console). |
| `SHOW_DEBUG_404` | `True` shows Django's detailed 404 page while developing. |

## Tests

```sh
python manage.py test
```

72 tests cover Google sign-in, account deletion, quiz and mock-exam creation, marks and the timer, multiple choice, photo and PDF uploads, page
ranges and private documents, partial-credit grading, provider fallback and retries, the mistake loop, login
lockout, error pages, security headers and the demo video's range requests. All AI calls are mocked, so the
tests run without an API key.

## Security

- Secrets live in `.env`; debug is off unless turned on.
- Live-site settings: HTTPS redirect, secure cookies, HSTS, no framing, strict referrer policy.
- Login lockout after 5 wrong passwords (15 minutes), logout only by form (POST), safe redirects.
- Google sign-in uses PKCE and starts only from a form POST; a Google login is never linked to an existing
  password account by email alone, so nobody can take over an account by registering someone else's address.
- Every quiz, attempt, book and past exam is checked against its owner; anything built from your files is private.
- Uploads are size-limited and checked by content (a real PDF, a real image).
- An hourly AI limit per account protects the free API quota.
- A privacy page (`/privacy/`) says what is stored, and "Delete account" (password or username to confirm) removes the account and all its data.
- Custom 400, 403, 404, 500 and expired-form pages (preview them at `/preview-error/404/` with `DEBUG=True`).

## Deploying

SkillCheck runs on [PythonAnywhere](https://www.pythonanywhere.com)'s free plan: a manual-configuration web app
with Python 3.13, a virtualenv with `requirements.txt`, a `.env` with `DEBUG=False`, `migrate` and
`collectstatic`, a static files mapping from `/static/` to `staticfiles/`, and HTTPS forced. Free web apps need to
be renewed once a month from the Web tab.

## Project structure

```
ai/            AI client (Gemini/Groq + fallback), quiz prompts, photo reading, PDF text, YouTube, rate limit
quizapp/       Models, views, forms, templates, static files (CSS, JS, demo video) and tests
User/          Registration and login
SkillCheck/    Django settings and URLs
scripts/       build_dark_css.py: generates the dark theme from style.css (pip install tinycss2)
docs/          README images
```

## Roadmap

- Spaced-repetition reminders for weak topics
- A topic breakdown across years of past exams
- Measuring grader accuracy against answers graded by hand
