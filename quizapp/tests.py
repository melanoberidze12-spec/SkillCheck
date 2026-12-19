from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from ai.client import AIError, parse_json
from .models import Attempt, Question, Quiz


class ParseJsonTests(TestCase):
    def test_plain_and_fenced_json(self):
        self.assertEqual(parse_json('{"a": 1}'), {"a": 1})
        self.assertEqual(parse_json('Sure!\n```json\n{"a": [1, 2]}\n```'), {"a": [1, 2]})

    def test_garbage_raises(self):
        with self.assertRaises(AIError):
            parse_json("no json here")


@override_settings(GEMINI_API_KEY="test-key")
class QuizFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("melo", password="pass12345!")
        self.other = User.objects.create_user("other", password="pass12345!")
        self.client.login(username="melo", password="pass12345!")

    def _quiz(self, creator=None):
        quiz = Quiz.objects.create(creator=creator or self.user, topic="Operating systems",
                                   focus_area="fork()", num_questions=2, difficulty="easy")
        q1 = Question.objects.create(quiz=quiz, question_text="What does fork() return to the child?")
        q2 = Question.objects.create(quiz=quiz, question_text="What is a zombie process?")
        return quiz, q1, q2

    @patch("quizapp.views.generate_questions", return_value=["Q one?", "Q two?"])
    def test_create_quiz_saves_questions(self, _gen):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "processes", "num_questions": 2, "difficulty": "easy"})
        self.assertEqual(resp.status_code, 200)
        quiz = Quiz.objects.get()
        self.assertEqual(list(quiz.questions.values_list("question_text", flat=True)), ["Q one?", "Q two?"])

    @patch("quizapp.views.generate_questions", side_effect=AIError("AI is busy."))
    def test_create_quiz_ai_failure_keeps_form(self, _gen):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "processes", "num_questions": 2, "difficulty": "easy"})
        self.assertContains(resp, "AI is busy.")
        self.assertFalse(Quiz.objects.exists())

    def test_too_many_questions_rejected(self):
        resp = self.client.post(reverse("quiz_create"), {
            "topic": "OS", "focus_area": "x", "num_questions": 50, "difficulty": "easy"})
        self.assertContains(resp, "between 1 and 20")

    def test_take_quiz_grades_in_one_call(self):
        quiz, q1, q2 = self._quiz()
        grades = {q1.id: {"correct": True, "correct_answer": "", "feedback": ""},
                  q2.id: {"correct": True, "correct_answer": "A finished child not yet reaped.", "feedback": "Answer it."}}
        with patch("quizapp.views.grade_answers", return_value=grades) as grade:
            resp = self.client.post(reverse("take_quiz", args=[quiz.id]), {
                f"question_{q1.id}": "0", f"question_{q2.id}": ""})
        self.assertEqual(grade.call_count, 1)
        attempt = Attempt.objects.get()
        # q2 was left empty, so it can't count as correct even if the AI said so.
        self.assertEqual(attempt.score, 1)
        self.assertContains(resp, "1/2")

    def test_missing_quiz_is_404(self):
        self.assertEqual(self.client.get(reverse("quiz_preview", args=[999])).status_code, 404)
        self.assertEqual(self.client.get(reverse("take_quiz", args=[999])).status_code, 404)

    def test_attempt_page_and_permissions(self):
        quiz, q1, _ = self._quiz(creator=self.other)
        att = Attempt.objects.create(quiz=quiz, user=self.user, score=0)
        self.assertEqual(self.client.get(reverse("attempt", args=[att.id])).status_code, 200)
        # Only the creator can see all attempts on a quiz.
        resp = self.client.get(reverse("quiz_attempts", args=[quiz.id]))
        self.assertRedirects(resp, reverse("not_allowed"), target_status_code=403)

    def test_pages_render(self):
        self._quiz()
        for name in ["home", "about", "quizzes", "my_quizzes", "my_attempts"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


class AIQuizParsingTests(TestCase):
    @patch("ai.quiz.chat_json", return_value={"questions": [" A? ", "", "B?", "C?"]})
    def test_generate_questions_cleans_and_limits(self, _c):
        from ai.quiz import generate_questions
        self.assertEqual(generate_questions("t", "f", "easy", 2), ["A?", "B?"])

    @patch("ai.quiz.chat_json", return_value={"results": [
        {"id": "3", "correct": True, "correct_answer": "x", "feedback": "ok"},
        {"id": "bad"}]})
    def test_grade_answers_maps_ids(self, _c):
        from ai.quiz import grade_answers
        out = grade_answers([{"id": 3, "question": "q", "answer": "a"}])
        self.assertEqual(out, {3: {"correct": True, "correct_answer": "x", "feedback": "ok"}})
