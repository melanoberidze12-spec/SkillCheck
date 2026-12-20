from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from openai import APIConnectionError

from ai.client import AIError, chat, chat_json, parse_json
from .models import Attempt, Document, Question, Quiz, UserResponse

def _q(text, ref, points, **extra):
    row = {"question": text, "type": "open", "options": [], "correct": None, "reference_answer": ref,
           "key_points": points, "video_query": "fork system call explained", "page": None}
    row.update(extra)
    return row


GENERATED = [
    _q("What does fork() return to the child?", "0", ["returns 0 in child"]),
    _q("What is a zombie process?", "A finished child not yet reaped.", ["finished", "not reaped"]),
]


class ParseJsonTests(TestCase):
    def test_plain_and_fenced_json(self):
        self.assertEqual(parse_json('{"a": 1}'), {"a": 1})
        self.assertEqual(parse_json('Sure!\n```json\n{"a": [1, 2]}\n```'), {"a": [1, 2]})

    def test_garbage_raises(self):
        with self.assertRaises(AIError):
            parse_json("no json here")


@override_settings(AI_PROVIDER="gemini", GEMINI_API_KEY="g", GROQ_API_KEY="q", AI_MODEL="")
class FallbackTests(TestCase):
    def test_falls_back_to_second_provider(self):
        calls = []

        def fake(name, messages, max_tokens, json_mode=False):
            calls.append(name)
            if name == "gemini":
                raise APIConnectionError(request=None)
            return "hello"

        with patch("ai.client._call", side_effect=fake):
            self.assertEqual(chat("hi"), "hello")
        self.assertEqual(calls, ["gemini", "groq"])

    def test_cut_off_json_retries_next_provider(self):
        calls = []

        def fake(name, messages, max_tokens, json_mode=False):
            calls.append((name, json_mode))
            return '{"questions": [{"question": "Wha' if name == "gemini" else '{"questions": []}'

        with patch("ai.client._call", side_effect=fake):
            self.assertEqual(chat_json("hi"), {"questions": []})
        self.assertEqual(calls, [("gemini", True), ("groq", True)])

    @override_settings(GROQ_API_KEY="")
    def test_cut_off_json_retries_with_bigger_budget(self):
        budgets = []

        def fake(name, messages, max_tokens, json_mode=False):
            budgets.append(max_tokens)
            return '{"ok": true}' if len(budgets) == 2 else '{"ok": tr'

        with patch("ai.client._call", side_effect=fake):
            self.assertEqual(chat_json("hi", max_tokens=1000), {"ok": True})
        self.assertEqual(budgets, [1000, 2000])

    @override_settings(GROQ_API_KEY="")
    def test_bad_json_everywhere_gives_format_error(self):
        with patch("ai.client._call", return_value="not json"):
            with self.assertRaisesMessage(AIError, "expected format"):
                chat_json("hi")

    @override_settings(GROQ_API_KEY="")
    def test_no_fallback_without_key(self):
        with patch("ai.client._call", side_effect=APIConnectionError(request=None)):
            with self.assertRaises(AIError):
                chat("hi")


@override_settings(GEMINI_API_KEY="test-key")
class QuizFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")
        self.other = User.objects.create_user("other", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")

    def _quiz(self, creator=None):
        quiz = Quiz.objects.create(creator=creator or self.user, topic="Operating systems",
                                   focus_area="fork()", num_questions=2, difficulty="easy")
        q1 = Question.objects.create(quiz=quiz, question_text=GENERATED[0]["question"], key_points=["returns 0 in child"])
        q2 = Question.objects.create(quiz=quiz, question_text=GENERATED[1]["question"], key_points=["finished", "not reaped"])
        return quiz, q1, q2

    @patch("quizapp.views.generate_questions", return_value=GENERATED)
    def test_create_quiz_saves_questions_and_opens_it(self, _gen):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "processes", "num_questions": 2, "difficulty": "easy", "language": "English"})
        quiz = Quiz.objects.get()
        self.assertRedirects(resp, reverse("take_quiz", args=[quiz.id]))
        self.assertEqual(quiz.questions.count(), 2)
        self.assertEqual(quiz.questions.first().key_points, ["returns 0 in child"])

    @patch("quizapp.views.generate_questions", side_effect=AIError("AI is busy."))
    def test_create_quiz_ai_failure_keeps_form(self, _gen):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "processes", "num_questions": 2, "difficulty": "easy", "language": "English"})
        self.assertContains(resp, "AI is busy.")
        self.assertFalse(Quiz.objects.exists())

    def test_too_many_questions_rejected(self):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "x", "num_questions": 50, "difficulty": "easy", "language": "English"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Quiz.objects.exists())

    def test_take_quiz_partial_credit(self):
        quiz, q1, q2 = self._quiz()
        grades = {q1.id: {"score": 0.5, "feedback": "Say what the parent gets.", "model_answer": "0 in child, PID in parent.",
                          "missed_points": ["parent gets PID"]}}
        with patch("quizapp.views.grade_answers", return_value=grades) as grade:
            resp = self.client.post(reverse("take_quiz", args=[quiz.id]), {
                f"question_{q1.id}": "0", f"question_{q2.id}": ""})
        # Only answered questions go to the AI, in one call.
        self.assertEqual(grade.call_count, 1)
        self.assertEqual([i["id"] for i in grade.call_args.args[0]], [q1.id])
        attempt = Attempt.objects.get()
        self.assertRedirects(resp, reverse("attempt", args=[attempt.id]))
        self.assertEqual((attempt.score, attempt.max_score, attempt.percent), (0.5, 2, 25))
        empty = UserResponse.objects.get(question=q2)
        self.assertEqual(empty.score, 0)
        self.assertEqual(empty.missed_points, ["finished", "not reaped"])
        page = self.client.get(reverse("attempt", args=[attempt.id]))
        self.assertContains(page, "Partly right")
        self.assertContains(page, "parent gets PID")

    def test_practise_mistakes_builds_targeted_quiz(self):
        quiz, q1, q2 = self._quiz()
        att = Attempt.objects.create(quiz=quiz, user=self.user, score=1, max_score=2)
        UserResponse.objects.create(question=q1, user=self.user, attempt=att, answer="0", score=1)
        UserResponse.objects.create(question=q2, user=self.user, attempt=att, answer="?", score=0,
                                    missed_points=["not reaped"])
        with patch("quizapp.views.generate_questions", return_value=GENERATED) as gen:
            resp = self.client.post(reverse("practise_mistakes", args=[att.id]))
        new = Quiz.objects.exclude(id=quiz.id).get()
        self.assertRedirects(resp, reverse("take_quiz", args=[new.id]))
        self.assertEqual(new.source_attempt, att)
        self.assertIn("not reaped", gen.call_args.args[1])

    def test_cannot_practise_someone_elses_attempt(self):
        quiz, _, _ = self._quiz()
        att = Attempt.objects.create(quiz=quiz, user=self.other, score=0, max_score=2)
        self.assertEqual(self.client.post(reverse("practise_mistakes", args=[att.id])).status_code, 404)

    def test_missing_quiz_is_404(self):
        self.assertEqual(self.client.get(reverse("quiz_preview", args=[999])).status_code, 404)
        self.assertEqual(self.client.get(reverse("take_quiz", args=[999])).status_code, 404)

    def test_attempt_permissions(self):
        quiz, _, _ = self._quiz(creator=self.other)
        att = Attempt.objects.create(quiz=quiz, user=self.user, score=0, max_score=2)
        self.assertEqual(self.client.get(reverse("attempt", args=[att.id])).status_code, 200)
        resp = self.client.get(reverse("quiz_attempts", args=[quiz.id]))
        self.assertRedirects(resp, reverse("not_allowed"), target_status_code=403)

    def test_dashboard_shows_stats_and_weak_topics(self):
        quiz, _, _ = self._quiz()
        Attempt.objects.create(quiz=quiz, user=self.user, score=1, max_score=2)
        resp = self.client.get(reverse("home"))
        self.assertContains(resp, "50%")
        self.assertContains(resp, "Needs practice")

    def test_pages_render(self):
        self._quiz()
        for name in ["home", "about", "case_study", "quizzes", "my_quizzes", "my_attempts", "quiz_create"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.client.logout()
        page = self.client.get(reverse("home"))
        self.assertContains(page, "Rehearse your")
        self.assertContains(page, "/demo.mp4")
        self.assertContains(page, "See it in action")


class AIQuizParsingTests(TestCase):
    @patch("ai.quiz.chat_json", return_value={"questions": [
        {"question": " A? ", "reference_answer": "a", "key_points": ["x", ""]}, {"question": ""}, "B?", {"question": "C?"}]})
    def test_generate_questions_cleans_and_limits(self, _c):
        from ai.quiz import generate_questions
        out = generate_questions("t", "f", "easy", 2)
        self.assertEqual([(o["question"], o["type"], o["key_points"]) for o in out], [("A?", "open", ["x"]), ("B?", "open", [])])

    @patch("ai.quiz.chat_json", return_value={"results": [
        {"id": "3", "score": 0.6, "feedback": "ok", "model_answer": "m", "missed_points": ["p"]},
        {"id": 4, "correct": True}, {"id": "bad"}]})
    def test_grade_answers_rounds_scores(self, _c):
        from ai.quiz import grade_answers
        out = grade_answers([{"id": 3, "question": "q", "answer": "a"}, {"id": 4, "question": "q", "answer": "a"}])
        self.assertEqual(out[3], {"score": 0.5, "feedback": "ok", "model_answer": "m", "missed_points": ["p"]})
        self.assertEqual(out[4]["score"], 1.0)


@override_settings(GEMINI_API_KEY="test-key", YOUTUBE_API_KEY="")
class NewFeatureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")
        self.other = User.objects.create_user("other", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")

    def test_mcq_is_graded_without_ai(self):
        quiz = Quiz.objects.create(creator=self.user, topic="OS", num_questions=1, question_type="mcq")
        q = Question.objects.create(quiz=quiz, question_text="fork() returns what in the child?", qtype="mcq",
                                    options=["The PID", "0", "-1", "1"], correct_option=1,
                                    reference_answer="The child gets 0.", video_query="fork return value")
        with patch("quizapp.views.grade_answers") as grade:
            resp = self.client.post(reverse("take_quiz", args=[quiz.id]), {f"question_{q.id}": "0"})
        grade.assert_not_called()
        r = UserResponse.objects.get()
        self.assertEqual((r.score, r.answer, r.model_answer), (0.0, "The PID", "0"))
        page = self.client.get(resp.url)
        self.assertContains(page, "Correct answer")
        # Wrong answers get a YouTube link for the concept.
        self.assertContains(page, "youtube.com/results?search_query=fork+return+value")

    @patch("quizapp.views.generate_questions", return_value=[
        _q("Which call creates a process?", "fork()", ["fork"], type="mcq", options=["exec", "fork", "wait", "exit"], correct=1)])
    def test_mcq_quiz_creation_and_form(self, gen):
        self.client.post(reverse("quiz_create"), {"topic": "OS", "num_questions": 1, "difficulty": "easy",
                                                  "language": "English", "question_type": "mcq"})
        self.assertEqual(gen.call_args.kwargs["question_type"], "mcq")
        q = Question.objects.get()
        self.assertTrue(q.is_mcq)
        page = self.client.get(reverse("take_quiz", args=[q.quiz_id]))
        self.assertContains(page, 'type="radio"', count=4)

    def test_malformed_mcq_falls_back_to_open(self):
        from ai.quiz import generate_questions
        with patch("ai.quiz.chat_json", return_value={"questions": [{"type": "mcq", "question": "Q?", "options": ["a"], "correct": 5}]}):
            out = generate_questions("t", "", "easy", 1, question_type="mcq")
        self.assertEqual((out[0]["type"], out[0]["options"], out[0]["correct"]), ("open", [], None))

    def test_upload_text_document_and_quiz_from_pages(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        text = ("Processes are created with fork().\n\n" * 120) + ("Zombie processes wait to be reaped.\n\n" * 120)
        resp = self.client.post(reverse("library"), {"title": "OS notes",
                                                     "files": SimpleUploadedFile("os.txt", text.encode())})
        doc = Document.objects.get()
        self.assertGreater(doc.num_pages, 1)
        self.assertIn(f"document={doc.id}", resp.url)
        rows = [_q("What creates a process?", "fork()", ["fork"], page=1)]
        with patch("quizapp.views.generate_questions", return_value=rows) as gen:
            self.client.post(reverse("quiz_create"), {"topic": "OS", "num_questions": 1, "difficulty": "easy",
                                                      "language": "English", "document": doc.id,
                                                      "page_from": 1, "page_to": 1})
        self.assertIn("[Page 1]", gen.call_args.kwargs["source_text"])
        quiz = Quiz.objects.get()
        self.assertEqual((quiz.document, quiz.page_from, quiz.page_to, quiz.is_public), (doc, 1, 1, False))
        self.assertEqual(quiz.questions.get().source_page, 1)
        # Private quizzes don't show on Explore, and others can't open them.
        self.assertNotContains(self.client.get(reverse("quizzes")), "What creates a process")
        self.client.logout()
        self.client.login(username="other", password="pass12345!")
        self.assertRedirects(self.client.get(reverse("take_quiz", args=[quiz.id])), reverse("not_allowed"),
                             target_status_code=403)

    def test_page_range_validation(self):
        doc = Document.objects.create(owner=self.user, title="Book", filename="b.txt", pages=["one", "two"])
        resp = self.client.post(reverse("quiz_create"), {"topic": "B", "num_questions": 1, "difficulty": "easy",
                                                         "language": "English", "document": doc.id, "page_from": 5})
        self.assertContains(resp, "This document has 2 pages")
        self.assertFalse(Quiz.objects.exists())

    def test_cannot_use_someone_elses_document(self):
        doc = Document.objects.create(owner=self.other, title="Secret", filename="s.txt", pages=["x"])
        resp = self.client.post(reverse("quiz_create"), {"topic": "B", "num_questions": 1, "difficulty": "easy",
                                                         "language": "English", "document": doc.id})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Quiz.objects.exists())

    def test_bad_file_type_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        resp = self.client.post(reverse("library"), {"files": SimpleUploadedFile("x.docx", b"abc")})
        self.assertContains(resp, "Please upload a PDF")

    @override_settings(YOUTUBE_API_KEY="yt")
    def test_youtube_api_results_are_cached(self):
        from ai.youtube import videos_for
        quiz = Quiz.objects.create(creator=self.user, topic="OS", num_questions=1)
        q = Question.objects.create(quiz=quiz, question_text="Q", video_query="zombie process")
        fake = [{"title": "Zombie processes", "channel": "CS Channel", "url": "https://www.youtube.com/watch?v=abc"}]
        with patch("ai.youtube.fetch_videos", return_value=fake) as fetch:
            videos_for(q)
            q.refresh_from_db()
            out = videos_for(q)
        fetch.assert_called_once()
        self.assertEqual(out["videos"], fake)

    def test_pdf_extraction(self):
        import io
        from pypdf import PdfWriter
        from ai.documents import DocumentError, extract_pages
        buf = io.BytesIO()
        w = PdfWriter()
        w.add_blank_page(200, 200)
        w.write(buf)
        buf.seek(0)
        buf.name = "blank.pdf"
        with self.assertRaisesMessage(DocumentError, "couldn't find any text"):
            extract_pages(buf)


@override_settings(GEMINI_API_KEY="test-key", YOUTUBE_API_KEY="")
class RereadPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")
        self.doc = Document.objects.create(owner=self.user, title="OS Workbook", filename="w.pdf",
                                           pages=["Intro", "fork() returns 0 in the child.", "Zombies"])
        quiz = Quiz.objects.create(creator=self.user, topic="OS", num_questions=2, document=self.doc,
                                   page_from=1, page_to=3, is_public=False)
        q1 = Question.objects.create(quiz=quiz, question_text="fork?", source_page=2)
        q2 = Question.objects.create(quiz=quiz, question_text="zombie?", source_page=3)
        self.att = Attempt.objects.create(user=self.user, quiz=quiz, score=1, max_score=2)
        UserResponse.objects.create(question=q1, user=self.user, attempt=self.att, answer="x", score=0)
        UserResponse.objects.create(question=q2, user=self.user, attempt=self.att, answer="y", score=1, is_correct=True)

    def test_results_point_to_pages_to_reread(self):
        page = self.client.get(reverse("attempt", args=[self.att.id]))
        self.assertContains(page, "Reread page 2 of")
        self.assertContains(page, reverse("read_page", args=[self.doc.id, 2]))
        self.assertNotContains(page, "Reread page 3")  # answered correctly

    def test_read_page_shows_text_and_is_private(self):
        page = self.client.get(reverse("read_page", args=[self.doc.id, 2]) + "?back=https://evil.example/")
        self.assertContains(page, "fork() returns 0 in the child.")
        self.assertNotContains(page, "evil.example")
        self.assertRedirects(self.client.get(reverse("read_page", args=[self.doc.id, 99])),
                             reverse("read_page", args=[self.doc.id, 3]))
        User.objects.create_user("other", password="pass12345!")
        self.client.login(username="other", password="pass12345!")
        self.assertEqual(self.client.get(reverse("read_page", args=[self.doc.id, 2])).status_code, 404)

    def test_deleted_book_still_names_the_page(self):
        self.doc.delete()
        page = self.client.get(reverse("attempt", args=[self.att.id]))
        self.assertContains(page, "Reread page 2 of your book")


def _jpeg_bytes(color=(200, 200, 255)):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, format="JPEG")
    return buf.getvalue()


@override_settings(GEMINI_API_KEY="test-key", YOUTUBE_API_KEY="")
class MockExamTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")

    def _exam_doc(self, title="SO 2025"):
        return Document.objects.create(owner=self.user, kind="exam", title=title, filename="photos",
                                       pages=["1. Explain fork(). (4 val.)\n2. Write a shell script (6 val.)"])

    def test_photo_upload_is_read_then_reviewed(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        photos = [SimpleUploadedFile(f"p{i}.jpg", _jpeg_bytes(), content_type="image/jpeg") for i in range(4)]
        with patch("ai.documents.transcribe", return_value=["Q1 text", "Q2 text", "Q3", "Q4"]) as tr:
            resp = self.client.post(reverse("past_exams"), {"title": "SO exam 2025", "files": photos})
        doc = Document.objects.get()
        self.assertEqual((doc.kind, doc.scanned, doc.num_pages), ("exam", True, 4))
        self.assertEqual(len(tr.call_args.args[0]), 4)
        self.assertRedirects(resp, reverse("edit_document", args=[doc.id]))
        # The student fixes a misread line, then goes on to the mock exam form.
        resp = self.client.post(reverse("edit_document", args=[doc.id]), {
            "title": "SO exam 2025", "page_1": "Q1 fixed", "page_2": "Q2 text", "page_3": "Q3", "page_4": "Q4",
            "next": "quiz"})
        doc.refresh_from_db()
        self.assertEqual(doc.pages[0], "Q1 fixed")
        self.assertRedirects(resp, reverse("quiz_create") + f"?exam={doc.id}")
        page = self.client.get(resp.url)
        self.assertContains(page, "SO exam 2025")
        self.assertContains(page, 'value="exam" id="id_mode_1" checked', html=False)

    def test_fake_photo_is_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        with patch("ai.documents.transcribe") as tr:
            resp = self.client.post(reverse("past_exams"), {"files": SimpleUploadedFile("x.jpg", b"not an image")})
        tr.assert_not_called()
        self.assertContains(resp, "isn&#x27;t an image")
        self.assertFalse(Document.objects.exists())

    def test_too_many_photos(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        photos = [SimpleUploadedFile(f"p{i}.jpg", _jpeg_bytes()) for i in range(16)]
        resp = self.client.post(reverse("past_exams"), {"files": photos})
        self.assertContains(resp, "up to 15 photos")

    def test_photos_need_gemini(self):
        from ai.vision import transcribe
        with override_settings(GEMINI_API_KEY="", GROQ_API_KEY="g"):
            with self.assertRaisesMessage(AIError, "needs a Gemini API key"):
                transcribe([_jpeg_bytes()])

    def test_mock_exam_uses_past_exam_style_marks_and_timer(self):
        exam = self._exam_doc()
        rows = [_q("Explain what fork() returns.", "0 in child", ["0 in child"], marks=8),
                _q("Which call reaps a child?", "wait()", ["wait"], type="mcq",
                   options=["exec", "wait", "kill", "exit"], correct=1, marks=2)]
        with patch("quizapp.views.generate_questions", return_value=rows) as gen:
            resp = self.client.post(reverse("quiz_create"), {
                "topic": "Operating systems", "num_questions": 2, "difficulty": "medium", "language": "English",
                "question_type": "mixed", "mode": "exam", "timer": "on", "time_limit": 30,
                "past_exams": [exam.id]})
        kwargs = gen.call_args.kwargs
        self.assertEqual(kwargs["mode"], "exam")
        self.assertIn("Explain fork()", kwargs["past_exam_text"])
        quiz = Quiz.objects.get()
        self.assertEqual((quiz.mode, quiz.time_limit, quiz.is_public), ("exam", 30, False))
        self.assertEqual(list(quiz.past_exams.all()), [exam])
        page = self.client.get(resp.url)
        self.assertContains(page, "data-remaining=")
        self.assertContains(page, "Hand in exam")
        self.assertContains(page, "8 marks")

    def test_timer_needs_minutes(self):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "num_questions": 2, "difficulty": "easy", "language": "English", "timer": "on"})
        self.assertContains(resp, "How many minutes?")
        self.assertFalse(Quiz.objects.exists())

    def test_no_timer_when_switched_off(self):
        with patch("quizapp.views.generate_questions", return_value=[_q("Q?", "a", ["a"])]):
            self.client.post(reverse("quiz_create"), {
                "topic": "OS", "num_questions": 1, "difficulty": "easy", "language": "English", "time_limit": 20})
        self.assertIsNone(Quiz.objects.get().time_limit)

    def test_exam_grading_uses_marks_and_records_time(self):
        quiz = Quiz.objects.create(creator=self.user, topic="OS", num_questions=2, mode="exam", time_limit=1)
        q1 = Question.objects.create(quiz=quiz, question_text="Open?", reference_answer="r", key_points=["k"], marks=15)
        q2 = Question.objects.create(quiz=quiz, question_text="MCQ?", qtype="mcq", options=["a", "b"],
                                     correct_option=0, marks=5)
        self.client.get(reverse("take_quiz", args=[quiz.id]))
        session = self.client.session
        session[f"quiz-start-{quiz.id}"] -= 125  # pretend 2 min 5 s passed
        session.save()
        grade = {q1.id: {"score": 0.5, "feedback": "half", "model_answer": "r", "missed_points": ["k"]}}
        with patch("quizapp.views.grade_answers", return_value=grade):
            resp = self.client.post(reverse("take_quiz", args=[quiz.id]),
                                    {f"question_{q1.id}": "something", f"question_{q2.id}": "0"})
        att = Attempt.objects.get()
        self.assertEqual((att.score, att.max_score), (12.5, 20))
        self.assertEqual(att.grade20, 12.5)
        self.assertGreaterEqual(att.time_taken, 125)
        self.assertTrue(att.overtime)
        page = self.client.get(resp.url)
        self.assertContains(page, "out of 20")
        self.assertContains(page, "7.5 / 15")
        self.assertContains(page, "over time")

    def test_reload_keeps_the_clock_running(self):
        quiz = Quiz.objects.create(creator=self.user, topic="OS", num_questions=1, time_limit=10)
        Question.objects.create(quiz=quiz, question_text="Q?")
        self.client.get(reverse("take_quiz", args=[quiz.id]))
        session = self.client.session
        session[f"quiz-start-{quiz.id}"] -= 240
        session.save()
        page = self.client.get(reverse("take_quiz", args=[quiz.id]))
        self.assertLessEqual(page.context["remaining"], 360)

    def test_marks_are_scaled_to_twenty(self):
        from ai.quiz import _scale_marks
        rows = [{"marks": 3}, {"marks": 3}, {"marks": 4}]
        _scale_marks(rows)
        self.assertEqual(sum(r["marks"] for r in rows), 20)
        self.assertEqual([r["marks"] for r in rows], [6, 6, 8])

    def test_theory_only_rule_in_prompt(self):
        from ai.quiz import generate_questions
        with patch("ai.quiz.chat_json", return_value={"questions": [{"question": "Q?", "marks": 20}]}) as cj:
            generate_questions("OS", "", "easy", 1, mode="exam", past_exam_text="1. Explain fork()")
        prompt = cj.call_args.args[0]
        self.assertIn("No practical parts", prompt)
        self.assertIn("<past_exams>", prompt)
        self.assertIn("adding up to exactly 20", prompt)

    def test_past_exams_are_private(self):
        exam = self._exam_doc()
        User.objects.create_user("other", password="pass12345!")
        self.client.logout()
        self.client.login(username="other", password="pass12345!")
        self.assertEqual(self.client.get(reverse("edit_document", args=[exam.id])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("past_exams")), "SO 2025")
        resp = self.client.post(reverse("quiz_create"), {"topic": "B", "num_questions": 1, "difficulty": "easy",
                                                         "language": "English", "past_exams": [exam.id]})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Quiz.objects.exists())

    @override_settings(AI_HOURLY_LIMIT=1)
    def test_hourly_ai_limit(self):
        from django.core.cache import cache
        cache.clear()
        with patch("quizapp.views.generate_questions", return_value=[_q("Q?", "a", ["a"])]) as gen:
            data = {"topic": "OS", "num_questions": 1, "difficulty": "easy", "language": "English"}
            self.client.post(reverse("quiz_create"), data)
            resp = self.client.post(reverse("quiz_create"), data)
        self.assertEqual(gen.call_count, 1)
        self.assertContains(resp, "this hour")
        cache.clear()


class ErrorPageAndSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")

    @override_settings(DEBUG=False)
    def test_custom_404(self):
        resp = self.client.get("/this/does/not/exist/")
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, "This page skipped class.", status_code=404)
        self.assertContains(resp, "SkillCheck", status_code=404)

    def test_403_page_for_private_quiz(self):
        quiz = Quiz.objects.create(creator=self.user, topic="Secret", num_questions=1, is_public=False)
        User.objects.create_user("other", password="pass12345!")
        self.client.login(username="other", password="pass12345!")
        resp = self.client.get(reverse("take_quiz", args=[quiz.id]), follow=True)
        self.assertContains(resp, "isn't yours to open", status_code=403)

    def test_csrf_failure_page(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        resp = c.post(reverse("login"), {"username": "melo", "password": "x"})
        self.assertContains(resp, "This page expired.", status_code=403)

    def test_500_template_renders_without_request(self):
        from django.template.loader import render_to_string
        self.assertIn("Something broke on our side.", render_to_string("500.html"))

    def test_logout_needs_post(self):
        self.client.login(username="melo", password="pass12345!")
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_lockout(self):
        from django.core.cache import cache
        cache.clear()
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "melo", "password": "wrong"})
        resp = self.client.post(reverse("login"), {"username": "melo", "password": "pass12345!"})
        self.assertEqual(resp.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)
        cache.clear()
        resp = self.client.post(reverse("login"), {"username": "melo", "password": "pass12345!"})
        self.assertEqual(resp.status_code, 302)

    def test_security_headers(self):
        resp = self.client.get(reverse("about"))
        self.assertEqual(resp["X-Frame-Options"], "DENY")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp["Referrer-Policy"], "same-origin")

    def test_nav_for_visitors_and_students(self):
        page = self.client.get(reverse("about"))
        self.assertContains(page, "Get started")
        self.assertNotContains(page, "Past exams")
        self.client.login(username="melo", password="pass12345!")
        page = self.client.get(reverse("my_attempts"))
        self.assertContains(page, "Past exams")
        self.assertContains(page, 'class="active">Results')
        self.assertContains(page, 'action="/user/logout/"')


class ErrorPreviewTests(TestCase):
    def test_preview_routes_exist_only_in_debug(self):
        from django.urls import NoReverseMatch, resolve, Resolver404
        # Tests run with DEBUG off, so the preview URL must not exist.
        with self.assertRaises(Resolver404):
            resolve('/preview-error/404/')


class DemoVideoTests(TestCase):
    def test_range_requests(self):
        from quizapp.views import DEMO_VIDEO
        size = DEMO_VIDEO.stat().st_size
        full = self.client.get(reverse("demo_video"))
        self.assertEqual((full.status_code, full["Accept-Ranges"]), (200, "bytes"))
        part = self.client.get(reverse("demo_video"), HTTP_RANGE="bytes=100-199")
        self.assertEqual(part.status_code, 206)
        self.assertEqual(part["Content-Range"], f"bytes 100-199/{size}")
        self.assertEqual(len(part.content), 100)
        tail = self.client.get(reverse("demo_video"), HTTP_RANGE="bytes=-10")
        self.assertEqual(len(tail.content), 10)
        self.assertEqual(self.client.get(reverse("demo_video"), HTTP_RANGE=f"bytes={size + 5}-").status_code, 416)


class WelcomePageTests(TestCase):
    def test_welcome_page_for_everyone_and_newbie_card(self):
        self.assertContains(self.client.get(reverse("welcome")), "See it in action")
        user = User.objects.create_user("melo", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")
        self.assertContains(self.client.get(reverse("welcome")), "See it in action")
        home = self.client.get(reverse("home"))
        self.assertContains(home, "New here? Watch the 2-minute demo")
        quiz = Quiz.objects.create(creator=user, topic="OS", num_questions=1)
        Attempt.objects.create(quiz=quiz, user=user, score=1, max_score=1)
        self.assertNotContains(self.client.get(reverse("home")), "New here?")


class FriendlyNotFoundTests(TestCase):
    @override_settings(DEBUG=True, SHOW_DEBUG_404=False)
    def test_own_404_page_while_developing(self):
        resp = self.client.get("/f")
        self.assertContains(resp, "This page skipped class.", status_code=404)

    @override_settings(DEBUG=True, SHOW_DEBUG_404=True)
    def test_debug_404_when_asked(self):
        resp = self.client.get("/f")
        self.assertEqual(resp.status_code, 404)
        self.assertNotContains(resp, "This page skipped class.", status_code=404)
