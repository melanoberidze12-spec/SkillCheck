from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import TemplateView

from ai.client import AIError
from ai.quiz import generate_questions, grade_answers

from .forms import QuizForm, TakeQuizForm
from .models import Attempt, Question, Quiz, UserResponse


def home(request):
    return render(request, 'home/index.html')


def about(request):
    return render(request, 'home/about.html')


class QuizCreateView(LoginRequiredMixin, View):
    def get(self, request):
        return render(request, 'quizapp/quiz_create.html', {'form': QuizForm()})

    def post(self, request):
        form = QuizForm(request.POST)
        if not form.is_valid():
            return render(request, 'quizapp/quiz_create.html', {'form': form})

        data = form.cleaned_data
        try:
            texts = generate_questions(
                topic=data['topic'],
                focus_area=data['focus_area'],
                difficulty=data['difficulty'],
                num_questions=data['num_questions'],
            )
        except AIError as exc:
            messages.error(request, str(exc))
            return render(request, 'quizapp/quiz_create.html', {'form': form})

        with transaction.atomic():
            quiz = form.save(commit=False)
            quiz.creator = request.user
            quiz.num_questions = len(texts)
            quiz.save()
            questions = [
                Question.objects.create(quiz=quiz, question_text=t, focus_area=data['focus_area'])
                for t in texts
            ]
        return render(request, 'quizapp/questions_generated.html', {'questions': questions, 'quiz': quiz})


class TakeQuiz(LoginRequiredMixin, View):
    def get(self, request, quiz_id):
        quiz = get_object_or_404(Quiz, id=quiz_id)
        questions = quiz.questions.all()
        return render(request, 'quizapp/take_quiz.html', {
            'quiz': quiz, 'questions': questions, 'form': TakeQuizForm(questions),
        })

    def post(self, request, quiz_id):
        quiz = get_object_or_404(Quiz, id=quiz_id)
        questions = list(quiz.questions.all())
        form = TakeQuizForm(questions, request.POST)
        if not form.is_valid():
            return render(request, 'quizapp/take_quiz.html', {'quiz': quiz, 'questions': questions, 'form': form})

        answers = {q.id: (form.cleaned_data.get(f'question_{q.id}') or '').strip() for q in questions}
        try:
            grades = grade_answers([
                {'id': q.id, 'question': q.question_text, 'answer': answers[q.id]} for q in questions
            ])
        except AIError as exc:
            messages.error(request, f'{exc} Your answers are still here.')
            return render(request, 'quizapp/take_quiz.html', {'quiz': quiz, 'questions': questions, 'form': form})

        results = []
        with transaction.atomic():
            attempt = Attempt.objects.create(quiz=quiz, user=request.user, score=0)
            for q in questions:
                g = grades.get(q.id, {})
                # An empty answer is never correct, whatever the AI says.
                correct = bool(answers[q.id]) and g.get('correct', False)
                UserResponse.objects.create(
                    question=q, user=request.user, answer=answers[q.id],
                    is_correct=correct, attempt=attempt,
                )
                results.append({
                    'question': q,
                    'answer': answers[q.id],
                    'correct': correct,
                    'correct_answer': g.get('correct_answer', ''),
                    'feedback': g.get('feedback', ''),
                })
            attempt.score = sum(r['correct'] for r in results)
            attempt.save()

        return render(request, 'quizapp/quiz_result.html', {
            'mark': attempt.score, 'total': len(questions), 'results': results, 'quiz': quiz,
        })


class QuizPreview(View):
    def get(self, request, quiz_id):
        quiz = get_object_or_404(Quiz, id=quiz_id)
        return render(request, 'quizapp/quiz_preview.html', {'quiz': quiz, 'num': quiz.questions.count()})


@login_required
def my_quizzes(request):
    quizzes = Quiz.objects.filter(creator=request.user).order_by('-created_at')
    return render(request, 'home/my_quizzes.html', {'quizzes': quizzes})


class QuizTemplateView(TemplateView):
    template_name = 'home/quizzes.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        quizzes = Quiz.objects.select_related('creator').order_by('-created_at')
        difficulty = self.request.GET.get('difficulty')
        num_questions = self.request.GET.get('num_questions')
        if difficulty:
            quizzes = quizzes.filter(difficulty__iexact=difficulty)
        if num_questions:
            try:
                quizzes = quizzes.filter(num_questions__gte=int(num_questions))
            except ValueError:
                pass
        context['page_obj'] = Paginator(quizzes, 10).get_page(self.request.GET.get('page'))
        return context


@login_required
def quiz_attempts(request, quiz_id):
    quiz = get_object_or_404(Quiz, id=quiz_id)
    if quiz.creator != request.user:
        return redirect('not_allowed')
    attempts = quiz.attempts.select_related('user').order_by('-submitted_at')
    return render(request, 'quizapp/attempts_on_quiz.html', {'quiz': quiz, 'attempts': attempts})


@login_required
def my_attempts(request):
    attempts = Attempt.objects.filter(user=request.user).select_related('quiz').order_by('-submitted_at')
    return render(request, 'home/my_attempts.html', {'attempts': attempts})


@login_required
def attempt(request, attempt_id):
    attmpt = get_object_or_404(Attempt.objects.select_related('quiz'), id=attempt_id)
    if attmpt.user != request.user and attmpt.quiz.creator != request.user:
        return redirect('not_allowed')
    responses = attmpt.responses.select_related('question').order_by('question_id')
    return render(request, 'quizapp/attempt.html', {
        'attempt': attmpt, 'responses': responses, 'total': responses.count(),
    })


def not_allowed(request):
    return render(request, 'home/not_allowed.html', status=403)
