from django.contrib.auth.models import User
from django.db import models


class Document(models.Model):
    """A book, notes or a past exam the user uploaded. Only the text is kept, page by page."""
    KINDS = [('book', 'Book or notes'), ('exam', 'Past exam')]
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=10, choices=KINDS, default='book')
    title = models.CharField(max_length=200)
    filename = models.CharField(max_length=255)
    pages = models.JSONField(default=list)
    scanned = models.BooleanField(default=False, help_text='Text was read from photos or scans.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def num_pages(self):
        return len(self.pages)

    def text_for(self, page_from, page_to):
        """Text of pages page_from..page_to (1-based, inclusive) with [Page N] markers."""
        chunks = []
        for n in range(page_from, page_to + 1):
            text = (self.pages[n - 1] or '').strip()
            if text:
                chunks.append(f"[Page {n}]\n{text}")
        return "\n\n".join(chunks)

    def full_text(self):
        return self.text_for(1, self.num_pages) if self.num_pages else ''

    def __str__(self):
        return self.title


class Quiz(models.Model):
    QUESTION_TYPES = [
        ('open', 'Open questions'),
        ('mcq', 'Multiple choice'),
        ('mixed', 'Mix of both'),
    ]
    MODES = [('quiz', 'Practice quiz'), ('exam', 'Mock exam')]
    DIFFICULTY_CHOICES = [
        ('easy', 'Easy'),
        ('medium', 'Medium'),
        ('hard', 'Hard'),
    ]
    creator = models.ForeignKey(User, on_delete=models.CASCADE, related_name="quizzes")
    topic = models.CharField(max_length=255)
    focus_area = models.CharField(max_length=255, blank=True)
    num_questions = models.PositiveIntegerField()
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default='easy')
    language = models.CharField(max_length=40, default='English')
    question_type = models.CharField(max_length=10, choices=QUESTION_TYPES, default='open')
    mode = models.CharField(max_length=10, choices=MODES, default='quiz')
    time_limit = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Minutes; empty means no timer.')
    past_exams = models.ManyToManyField(Document, blank=True, related_name='style_for_quizzes')
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.SET_NULL, related_name='quizzes')
    page_from = models.PositiveIntegerField(null=True, blank=True)
    page_to = models.PositiveIntegerField(null=True, blank=True)
    is_public = models.BooleanField(default=True, help_text='Shown on the Explore page.')
    source_attempt = models.ForeignKey(
        'Attempt', null=True, blank=True, on_delete=models.SET_NULL, related_name='practice_quizzes',
        help_text='Set when this quiz was generated to practise the mistakes of an earlier attempt.')
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_exam(self):
        return self.mode == 'exam'

    def __str__(self):
        return self.topic


class Question(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    question_text = models.TextField()
    qtype = models.CharField(max_length=10, default='open')  # 'open' or 'mcq'
    options = models.JSONField(default=list, blank=True)
    correct_option = models.PositiveSmallIntegerField(null=True, blank=True)
    source_page = models.PositiveIntegerField(null=True, blank=True)
    video_query = models.CharField(max_length=200, blank=True)
    videos = models.JSONField(default=list, blank=True)  # cached YouTube results
    reference_answer = models.TextField(blank=True)
    key_points = models.JSONField(default=list, blank=True)
    focus_area = models.CharField(max_length=255, blank=True)
    marks = models.FloatField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    @property
    def is_mcq(self):
        return self.qtype == 'mcq' and len(self.options) >= 2 and self.correct_option is not None

    @property
    def correct_text(self):
        if self.is_mcq and self.correct_option < len(self.options):
            return self.options[self.correct_option]
        return ''

    def __str__(self):
        return self.question_text[:60]


class Attempt(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    score = models.FloatField(default=0)
    max_score = models.FloatField(default=0)
    time_taken = models.PositiveIntegerField(null=True, blank=True, help_text='Seconds from start to submit.')
    time_limit = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Minutes allowed.')
    submitted_at = models.DateTimeField(auto_now_add=True)

    @property
    def percent(self):
        return round(100 * self.score / self.max_score) if self.max_score else 0

    @property
    def grade20(self):
        """Grade on the 0-20 scale used in Portugal, rounded to one decimal."""
        return round(20 * self.score / self.max_score, 1) if self.max_score else 0

    @property
    def time_used(self):
        """Time taken as m:ss, or '' when it wasn't recorded."""
        if self.time_taken is None:
            return ''
        return f"{self.time_taken // 60}:{self.time_taken % 60:02d}"

    @property
    def overtime(self):
        """Seconds past the time limit (with 30 s grace), or 0."""
        if not (self.time_limit and self.time_taken):
            return 0
        over = self.time_taken - self.time_limit * 60
        return over if over > 30 else 0

    def __str__(self):
        return f"{self.user} on {self.quiz} ({self.percent}%)"


class UserResponse(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="responses")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="responses")
    answer = models.TextField(blank=True)
    score = models.FloatField(default=0)  # 0, 0.5 or 1
    is_correct = models.BooleanField(null=True)
    feedback = models.TextField(blank=True)
    model_answer = models.TextField(blank=True)
    missed_points = models.JSONField(default=list, blank=True)

    @property
    def marks_earned(self):
        return round(self.score * self.question.marks, 2)

    class Meta:
        ordering = ['question_id']

    @property
    def verdict(self):
        if self.score >= 1:
            return 'correct'
        if self.score > 0:
            return 'partial'
        return 'incorrect'
