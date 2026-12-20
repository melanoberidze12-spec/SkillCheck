import re
import time
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from ai.client import AIError
from ai.documents import DocumentError, extract_files
from ai.limits import use_ai
from ai.vision import IMAGE_EXTENSIONS
from ai.quiz import generate_questions, grade_answers
from ai.youtube import videos_for

from .forms import DocumentForm, QuizForm, TakeQuizForm
from .models import Attempt, Document, Question, Quiz, UserResponse


def _create_quiz(user, *, topic, focus_area, difficulty, num_questions, language, question_type='open',
                 document=None, page_from=None, page_to=None, source_text=None, source_attempt=None, avoid=None,
                 mode='quiz', time_limit=None, past_exams=(), past_exam_text=None):
    """Ask the AI for questions and save the quiz. Raises AIError on failure."""
    use_ai(user)
    rows = generate_questions(topic, focus_area, difficulty, num_questions, language, avoid=avoid,
                              question_type=question_type, source_text=source_text,
                              mode=mode, past_exam_text=past_exam_text)
    with transaction.atomic():
        quiz = Quiz.objects.create(
            creator=user, topic=topic, focus_area=focus_area, difficulty=difficulty,
            num_questions=len(rows), language=language, question_type=question_type,
            document=document, page_from=page_from, page_to=page_to, mode=mode, time_limit=time_limit,
            # Quizzes built from someone's own book or past exams stay private.
            is_public=document is None and not past_exams, source_attempt=source_attempt)
        if past_exams:
            quiz.past_exams.set(past_exams)
        Question.objects.bulk_create([
            Question(quiz=quiz, question_text=r['question'], qtype=r['type'], options=r['options'],
                     correct_option=r['correct'], reference_answer=r['reference_answer'],
                     key_points=r['key_points'], video_query=r['video_query'], focus_area=focus_area,
                     marks=r.get('marks', 1.0),
                     source_page=r['page'] if document and r['page'] and page_from <= r['page'] <= page_to else None)
            for r in rows
        ])
    return quiz


def _stats(user):
    attempts = list(Attempt.objects.filter(user=user).select_related('quiz').order_by('-submitted_at'))
    if not attempts:
        return None
    avg = round(sum(a.percent for a in attempts) / len(attempts))
    by_topic = {}
    for a in attempts:
        by_topic.setdefault(a.quiz.topic.strip().lower(), []).append(a)
    topics = []
    for group in by_topic.values():
        latest = group[0]
        topics.append({
            'topic': latest.quiz.topic,
            'avg': round(sum(a.percent for a in group) / len(group)),
            'count': len(group),
            'latest_attempt': latest,
        })
    topics.sort(key=lambda t: t['avg'])
    return {
        'attempts': len(attempts),
        'avg': avg,
        'best': max(a.percent for a in attempts),
        'weak_topics': [t for t in topics if t['avg'] < 80][:3],
        'recent': attempts[:5],
    }


def home(request):
    context = {}
    if request.user.is_authenticated:
        context['form'] = QuizForm(user=request.user)
        context['stats'] = _stats(request.user)
    return render(request, 'home/index.html', context)


DEMO_VIDEO = Path(__file__).resolve().parent / 'static' / 'quizapp' / 'media' / 'skillcheck-demo.mp4'


def demo_video(request):
    """Serve the landing-page video with HTTP Range support, so the player can jump to a chapter."""
    if not DEMO_VIDEO.exists():
        raise Http404
    size = DEMO_VIDEO.stat().st_size
    m = re.match(r'bytes=(\d*)-(\d*)$', request.headers.get('Range', ''))
    if not m or (not m.group(1) and not m.group(2)):
        resp = FileResponse(open(DEMO_VIDEO, 'rb'), content_type='video/mp4')
        resp['Accept-Ranges'] = 'bytes'
        resp['Cache-Control'] = 'public, max-age=86400'
        return resp
    if m.group(1):
        start, end = int(m.group(1)), int(m.group(2) or size - 1)
    else:  # "bytes=-N": the last N bytes
        start, end = max(0, size - int(m.group(2))), size - 1
    end = min(end, size - 1, start + 4 * 1024 * 1024 - 1)  # at most 4 MB per answer
    if start >= size or start > end:
        resp = HttpResponse(status=416)
        resp['Content-Range'] = f'bytes */{size}'
        return resp
    with open(DEMO_VIDEO, 'rb') as fh:
        fh.seek(start)
        data = fh.read(end - start + 1)
    resp = HttpResponse(data, status=206, content_type='video/mp4')
    resp['Content-Range'] = f'bytes {start}-{end}/{size}'
    resp['Accept-Ranges'] = 'bytes'
    resp['Cache-Control'] = 'public, max-age=86400'
    return resp


def welcome(request):
    """The landing page, reachable when logged in too (and a link that always shows it)."""
    return render(request, 'home/welcome.html')


def about(request):
    return render(request, 'home/about.html')


def case_study(request):
    return render(request, 'home/case_study.html')


def privacy(request):
    return render(request, 'home/privacy.html', {'contact_email': settings.PRIVACY_CONTACT_EMAIL})


class QuizCreateView(LoginRequiredMixin, View):
    def get(self, request):
        initial = {k: request.GET[k] for k in ('topic', 'focus_area', 'document', 'page_from', 'page_to', 'mode')
                   if request.GET.get(k)}
        if request.GET.get('exam'):
            initial['past_exams'] = request.GET.getlist('exam')
            initial.setdefault('mode', 'exam')
        if initial.get('mode') == 'exam':
            initial.setdefault('timer', True)
            initial.setdefault('time_limit', 30)
        return render(request, 'quizapp/quiz_create.html', {'form': QuizForm(initial=initial, user=request.user)})

    def post(self, request):
        form = QuizForm(request.POST, user=request.user)
        if not form.is_valid():
            return render(request, 'quizapp/quiz_create.html', {'form': form})
        try:
            quiz = _create_quiz(request.user, **form.cleaned_data)
        except AIError as exc:
            messages.error(request, str(exc))
            return render(request, 'quizapp/quiz_create.html', {'form': form})
        return redirect('take_quiz', quiz_id=quiz.id)


def _get_quiz_for(request, quiz_id):
    quiz = get_object_or_404(Quiz, id=quiz_id)
    if not quiz.is_public and quiz.creator != request.user:
        return None
    return quiz


def _timer_key(quiz):
    return f'quiz-start-{quiz.id}'


class TakeQuiz(LoginRequiredMixin, View):
    def _render(self, request, quiz, questions, form):
        rows = [{'question': q, 'field': form[f'question_{q.id}']} for q in questions]
        remaining = None
        if quiz.time_limit:
            started = request.session.get(_timer_key(quiz), time.time())
            remaining = max(0, int(quiz.time_limit * 60 - (time.time() - started)))
        return render(request, 'quizapp/take_quiz.html', {
            'quiz': quiz, 'rows': rows, 'form': form, 'remaining': remaining,
            'total_marks': sum(q.marks for q in questions)})

    def get(self, request, quiz_id):
        quiz = _get_quiz_for(request, quiz_id)
        if quiz is None:
            return redirect('not_allowed')
        questions = list(quiz.questions.all())
        key = _timer_key(quiz)
        started = request.session.get(key)
        # The clock keeps running if the page is reloaded; a fresh start only after time is up.
        if started is None or (quiz.time_limit and time.time() - started > quiz.time_limit * 60 + 300):
            request.session[key] = time.time()
        return self._render(request, quiz, questions, TakeQuizForm(questions))

    def post(self, request, quiz_id):
        quiz = _get_quiz_for(request, quiz_id)
        if quiz is None:
            return redirect('not_allowed')
        questions = list(quiz.questions.all())
        form = TakeQuizForm(questions, request.POST)
        if not form.is_valid():
            return self._render(request, quiz, questions, form)

        answers = {q.id: form.answer_for(q) for q in questions}
        # Multiple choice is checked here; only answered open questions go to the AI (in one request).
        to_grade = [q for q in questions if answers[q.id] and not q.is_mcq]
        grades = {}
        if to_grade:
            try:
                use_ai(request.user)
                grades = grade_answers([
                    {'id': q.id, 'question': q.question_text, 'answer': answers[q.id],
                     'reference_answer': q.reference_answer, 'key_points': q.key_points}
                    for q in to_grade
                ], language=quiz.language)
            except AIError as exc:
                messages.error(request, f'{exc} Your answers are still here.')
                return self._render(request, quiz, questions, form)
        for q in questions:
            if q.is_mcq and answers[q.id]:
                right = answers[q.id] == str(q.correct_option)
                grades[q.id] = {'score': 1.0 if right else 0.0,
                                'feedback': 'Correct!' if right else q.reference_answer,
                                'model_answer': q.correct_text, 'missed_points': [] if right else q.key_points}
                answers[q.id] = q.options[int(answers[q.id])] if answers[q.id].isdigit() and int(answers[q.id]) < len(q.options) else answers[q.id]

        started = request.session.pop(_timer_key(quiz), None)
        elapsed = int(time.time() - started) if started else None
        with transaction.atomic():
            attempt = Attempt.objects.create(quiz=quiz, user=request.user,
                                             max_score=sum(q.marks for q in questions),
                                             time_taken=elapsed, time_limit=quiz.time_limit)
            total = 0.0
            for q in questions:
                g = grades.get(q.id, {})
                # Empty answers are never graded by the AI and always score 0.
                score = g.get('score', 0.0) if answers[q.id] else 0.0
                total += score * q.marks
                UserResponse.objects.create(
                    question=q, user=request.user, attempt=attempt, answer=answers[q.id],
                    score=score, is_correct=score >= 1,
                    feedback=g.get('feedback', '') if answers[q.id] else 'No answer given.',
                    model_answer=g.get('model_answer') or q.reference_answer,
                    missed_points=g.get('missed_points', q.key_points if not answers[q.id] else []),
                )
            attempt.score = total
            attempt.save(update_fields=['score'])
        return redirect('attempt', attempt_id=attempt.id)


@login_required
def attempt(request, attempt_id):
    att = get_object_or_404(Attempt.objects.select_related('quiz'), id=attempt_id)
    if att.user != request.user and att.quiz.creator != request.user:
        return redirect('not_allowed')
    responses = list(att.responses.select_related('question'))
    doc = att.quiz.document
    can_open_doc = bool(doc and doc.owner_id == request.user.id)
    counts = {'correct': 0, 'partial': 0, 'incorrect': 0}
    reread = set()
    for r in responses:
        counts[r.verdict] += 1
        # Help for anything that wasn't fully right: the book page to reread, and videos.
        r.learn = videos_for(r.question, att.quiz.topic) if r.verdict != 'correct' else None
        if r.learn and r.question.source_page:
            reread.add(r.question.source_page)
    return render(request, 'quizapp/attempt.html', {
        'attempt': att, 'responses': responses, 'counts': counts,
        'doc': doc, 'can_open_doc': can_open_doc, 'reread_pages': sorted(reread),
        'can_practise': att.user == request.user and counts['correct'] < len(responses),
    })


@login_required
def read_page(request, doc_id, page):
    """Show the text of one page of the user's own document, to reread what they got wrong."""
    doc = get_object_or_404(Document, id=doc_id, owner=request.user)
    if not 1 <= page <= doc.num_pages:
        return redirect('read_page', doc_id=doc.id, page=min(max(page, 1), max(doc.num_pages, 1)))
    back = request.GET.get('back', '')
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        back = ''
    return render(request, 'quizapp/read_page.html', {
        'doc': doc, 'page': page, 'text': doc.pages[page - 1], 'back': back,
        'prev': page - 1 if page > 1 else None, 'next': page + 1 if page < doc.num_pages else None,
    })


@login_required
def practise_mistakes(request, attempt_id):
    """Generate a fresh quiz that targets what was missed in an attempt."""
    att = get_object_or_404(Attempt.objects.select_related('quiz'), id=attempt_id, user=request.user)
    if request.method != 'POST':
        return redirect('attempt', attempt_id=att.id)
    weak = [r for r in att.responses.select_related('question') if r.score < 1]
    if not weak:
        messages.info(request, 'Nothing to practise: you got everything right!')
        return redirect('attempt', attempt_id=att.id)
    missed = []
    for r in weak:
        missed.extend(r.missed_points or r.question.key_points or [r.question.question_text])
    focus = '; '.join(dict.fromkeys(missed))[:250]
    src = att.quiz
    source_text = None
    if src.document_id and src.page_from:
        source_text = src.document.text_for(src.page_from, src.page_to)
    try:
        quiz = _create_quiz(
            request.user, topic=src.topic, focus_area=focus, difficulty=src.difficulty,
            num_questions=min(max(len(weak), 3), 10), language=src.language, source_attempt=att,
            question_type=src.question_type, document=src.document if source_text else None,
            page_from=src.page_from if source_text else None, page_to=src.page_to if source_text else None,
            source_text=source_text, avoid=[q.question_text for q in src.questions.all()])
    except AIError as exc:
        messages.error(request, str(exc))
        return redirect('attempt', attempt_id=att.id)
    messages.success(request, 'New practice quiz built from your mistakes.')
    return redirect('take_quiz', quiz_id=quiz.id)


class QuizPreview(View):
    def get(self, request, quiz_id):
        quiz = get_object_or_404(Quiz.objects.select_related('creator'), id=quiz_id)
        if not quiz.is_public and quiz.creator != request.user:
            return redirect('not_allowed')
        return render(request, 'quizapp/quiz_preview.html', {
            'quiz': quiz, 'num': quiz.questions.count(), 'attempts': quiz.attempts.count()})


@login_required
def my_quizzes(request):
    quizzes = (Quiz.objects.filter(creator=request.user)
               .annotate(n_attempts=Count('attempts')).order_by('-created_at'))
    return render(request, 'home/my_quizzes.html', {'quizzes': quizzes})


def quizzes(request):
    qs = Quiz.objects.filter(is_public=True).select_related('creator').annotate(n_attempts=Count('attempts')).order_by('-created_at')
    q = request.GET.get('q', '').strip()
    difficulty = request.GET.get('difficulty', '')
    if q:
        qs = qs.filter(Q(topic__icontains=q) | Q(focus_area__icontains=q))
    if difficulty:
        qs = qs.filter(difficulty=difficulty)
    page = Paginator(qs, 12).get_page(request.GET.get('page'))
    return render(request, 'home/quizzes.html', {'page_obj': page, 'q': q, 'difficulty': difficulty})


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


def _upload_page(request, kind):
    template = 'quizapp/library.html' if kind == 'book' else 'quizapp/past_exams.html'
    form = DocumentForm()
    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            files = form.cleaned_data['files']
            try:
                photos = [f for f in files if (f.name or '').lower().endswith(IMAGE_EXTENSIONS)]
                if photos:
                    use_ai(request.user, cost=-(-len(photos) // 3))  # one request per 3 photos
                pages, scanned = extract_files(files, kind)
            except (DocumentError, AIError) as exc:
                form.add_error('files', str(exc))
            else:
                first = files[0].name or 'Upload'
                title = form.cleaned_data['title'] or (first.rsplit('.', 1)[0] if len(files) == 1 else
                                                       ('Past exam' if kind == 'exam' else 'Scanned pages'))
                doc = Document.objects.create(owner=request.user, kind=kind, title=title[:200],
                                              filename=first[:255] if len(files) == 1 else f'{len(files)} photos',
                                              pages=pages, scanned=scanned)
                if scanned:
                    messages.success(request, f'Read {doc.num_pages} pages. Check the text below and fix anything '
                                              'that was misread, then save.')
                    return redirect('edit_document', doc_id=doc.id)
                return _after_upload(request, doc)
    docs = Document.objects.filter(owner=request.user, kind=kind).annotate(
        n_quizzes=Count('quizzes', distinct=True), n_mocks=Count('style_for_quizzes', distinct=True))
    return render(request, template, {'form': form, 'documents': docs})


def _after_upload(request, doc):
    if doc.kind == 'exam':
        messages.success(request, f'Added “{doc.title}”. Tick it when you create a mock exam.')
        return redirect(f"{reverse('quiz_create')}?exam={doc.id}")
    messages.success(request, f'Added “{doc.title}” ({doc.num_pages} pages). Pick the pages to study below.')
    return redirect(f"{reverse('quiz_create')}?document={doc.id}&topic={doc.title[:80]}")


@login_required
def library(request):
    return _upload_page(request, 'book')


@login_required
def past_exams(request):
    return _upload_page(request, 'exam')


MAX_PAGE_CHARS = 20000


@login_required
def edit_document(request, doc_id):
    """Review and correct text that was read from photos or typed in."""
    doc = get_object_or_404(Document, id=doc_id, owner=request.user)
    if request.method == 'POST':
        title = (request.POST.get('title') or '').strip()[:200] or doc.title
        pages = [(request.POST.get(f'page_{i}') or '').replace('\r\n', '\n').strip()[:MAX_PAGE_CHARS]
                 for i in range(1, doc.num_pages + 1)]
        if not any(pages):
            messages.error(request, 'At least one page needs some text.')
        else:
            doc.title, doc.pages = title, pages
            doc.save(update_fields=['title', 'pages'])
            if request.POST.get('next') == 'quiz':
                return _after_upload(request, doc)
            messages.success(request, 'Saved.')
            return redirect('past_exams' if doc.kind == 'exam' else 'library')
    return render(request, 'quizapp/edit_document.html', {
        'doc': doc, 'pages': list(enumerate(doc.pages, start=1))})


@login_required
def delete_document(request, doc_id):
    doc = get_object_or_404(Document, id=doc_id, owner=request.user)
    if request.method == 'POST':
        title = doc.title
        doc.delete()
        messages.success(request, f'Deleted “{title}”. Quizzes you made from it are kept.')
    return redirect('past_exams' if doc.kind == 'exam' else 'library')


def not_allowed(request):
    return render(request, '403.html', status=403)


def csrf_failure(request, reason=''):
    return render(request, '403_csrf.html', status=403)


ERROR_TEMPLATES = {400: '400.html', 403: '403.html', 404: '404.html', 419: '403_csrf.html', 500: '500.html'}


def preview_error(request, code):
    """Development only (DEBUG): see the error pages that visitors get on the live site."""
    if code not in ERROR_TEMPLATES:
        code = 404
    return render(request, ERROR_TEMPLATES[code], status=code if code != 419 else 403)
