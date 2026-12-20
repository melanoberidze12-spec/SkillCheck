from django import forms
from django.conf import settings

from .models import Document, Quiz

LANGUAGE_CHOICES = [(x, x) for x in ['English', 'Georgian', 'Portuguese', 'German', 'Spanish', 'French']]
MAX_SOURCE_CHARS = 60000      # about 15k tokens of book text per quiz
MAX_PAST_EXAM_CHARS = 30000   # past exams used as a style guide


class QuizForm(forms.ModelForm):
    num_questions = forms.IntegerField(min_value=1, max_value=20, initial=5, label='Questions')
    language = forms.ChoiceField(choices=LANGUAGE_CHOICES, initial='English')
    question_type = forms.ChoiceField(choices=Quiz.QUESTION_TYPES, initial='open', label='Question type',
                                      widget=forms.RadioSelect, required=False)
    document = forms.ModelChoiceField(queryset=Document.objects.none(), required=False,
                                      empty_label='AI general knowledge', label='Study from')
    page_from = forms.IntegerField(min_value=1, required=False, label='From page',
                                   widget=forms.NumberInput(attrs={'placeholder': '1'}))
    page_to = forms.IntegerField(min_value=1, required=False, label='To page',
                                 widget=forms.NumberInput(attrs={'placeholder': 'next 20'}))
    mode = forms.ChoiceField(choices=Quiz.MODES, initial='quiz', label='Format', widget=forms.RadioSelect,
                             required=False)
    timer = forms.BooleanField(required=False, label='Use a timer')
    time_limit = forms.IntegerField(min_value=1, max_value=240, required=False, label='Minutes',
                                    widget=forms.NumberInput(attrs={'placeholder': 'e.g. 30'}))
    past_exams = forms.ModelMultipleChoiceField(queryset=Document.objects.none(), required=False,
                                                label='Copy the style of', widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Quiz
        fields = ['topic', 'focus_area', 'difficulty', 'num_questions', 'language', 'question_type',
                  'document', 'page_from', 'page_to', 'mode', 'time_limit', 'past_exams']
        labels = {'focus_area': 'Focus (optional)'}
        widgets = {
            'topic': forms.TextInput(attrs={'placeholder': 'e.g. Operating systems', 'autofocus': True}),
            'focus_area': forms.TextInput(attrs={'placeholder': 'e.g. fork(), zombie processes, scheduling'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and user.is_authenticated:
            self.fields['document'].queryset = Document.objects.filter(owner=user, kind='book')
            self.fields['past_exams'].queryset = Document.objects.filter(owner=user, kind='exam')

    def clean_num_questions(self):
        n = self.cleaned_data['num_questions']
        if not 1 <= n <= 20:
            raise forms.ValidationError('Choose between 1 and 20 questions.')
        return n

    def clean(self):
        data = super().clean()
        data['question_type'] = data.get('question_type') or 'open'
        data['mode'] = data.get('mode') if data.get('mode') in dict(Quiz.MODES) else 'quiz'
        if data.pop('timer', False):
            if not data.get('time_limit'):
                self.add_error('time_limit', 'How many minutes? (1 to 240)')
        else:
            data['time_limit'] = None
        exams = list(data.get('past_exams') or [])
        data['past_exams'] = exams
        data['past_exam_text'] = None
        if exams:
            share = MAX_PAST_EXAM_CHARS // len(exams)
            data['past_exam_text'] = "\n\n".join(
                f"=== Past exam: {e.title} ===\n{e.full_text()[:share]}" for e in exams)
        doc = data.get('document')
        if not doc:
            data['page_from'] = data['page_to'] = None
            return data
        first = data.get('page_from') or 1
        last = data.get('page_to') or min(doc.num_pages, first + 19)
        if first > doc.num_pages:
            self.add_error('page_from', f'This document has {doc.num_pages} pages.')
            return data
        last = min(last, doc.num_pages)
        if last < first:
            self.add_error('page_to', '"To page" must be after "From page".')
            return data
        text = doc.text_for(first, last)
        if not text.strip():
            self.add_error('page_from', 'Those pages have no readable text. Try other pages.')
        elif len(text) > MAX_SOURCE_CHARS:
            self.add_error('page_to', 'That is a lot of text for one quiz. Choose fewer pages (about 20).')
        data['page_from'], data['page_to'], data['source_text'] = first, last, text
        return data


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """A file field that accepts several files (Django's documented pattern)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', MultipleFileInput(attrs={'accept': '.pdf,.txt,.md,.jpg,.jpeg,.png,.webp'}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)]


class DocumentForm(forms.Form):
    files = MultipleFileField(label='PDF, text file or photos')
    title = forms.CharField(max_length=200, required=False, label='Title (optional)',
                            widget=forms.TextInput(attrs={'placeholder': 'e.g. Operating Systems, chapters 3-5'}))

    def clean_files(self):
        files = self.cleaned_data['files']
        total = sum(f.size for f in files)
        if total > settings.MAX_DOCUMENT_MB * 1024 * 1024:
            raise forms.ValidationError(f'Uploads can be up to {settings.MAX_DOCUMENT_MB} MB in total.')
        return files


class TakeQuizForm(forms.Form):
    def __init__(self, questions, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for question in questions:
            name = f'question_{question.id}'
            if question.is_mcq:
                self.fields[name] = forms.ChoiceField(
                    label=question.question_text, required=False, widget=forms.RadioSelect,
                    choices=[(str(i), opt) for i, opt in enumerate(question.options)])
            else:
                self.fields[name] = forms.CharField(
                    label=question.question_text, required=False, max_length=3000,
                    widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Answer in your own words…'}))

    def answer_for(self, question):
        return (self.cleaned_data.get(f'question_{question.id}') or '').strip()
