# SkillCheck

An AI study tool for exam season. Type a topic, get a short quiz with open-ended questions,
answer in your own words, and get each answer graded with a model answer and a tip on what to improve.

I use it when I'm overwhelmed before exams and want to learn by being tested instead of rereading notes.

## Features

- **AI-generated quizzes**: choose topic, focus area, difficulty and up to 20 questions.
- **Open-ended answers, AI grading**: the whole quiz is graded in a single request, with a model answer
  and one improvement tip per question. Empty answers never count as correct, and the grader is told
  to ignore instructions hidden inside answers.
- **History**: every attempt is saved, so you can review past answers and scores.
- **Works on free AI tiers**: switch between Google Gemini and Groq with one setting.

## Tech stack

Python · Django 5 · OpenAI-compatible client (Gemini / Groq) · SQLite · HTML/CSS/JavaScript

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

## Tests

```sh
python manage.py test
```

The AI calls are mocked in tests, so they run without an API key.

## Roadmap

- Rubric-based grading with partial credit
- Weak-topic tracking and "practice my weak spots" quizzes
- YouTube video suggestions for topics I get wrong
- Upload a book or PDF and get quizzed on a chapter, with page references
- Grader accuracy evaluation against hand-graded answers

## Background

Started as a university team project; redesigned and rebuilt by me.
