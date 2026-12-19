from django import forms
from .models import Quiz

class QuizForm(forms.ModelForm):
    class Meta:
        model = Quiz
        fields = ['topic', 'num_questions', 'focus_area' , 'difficulty']  # Include fields that the user will fill out
        widgets = {
            'focus_area': forms.Textarea(attrs={'rows': 4, 'cols': 50}),
        }

    def clean_num_questions(self):
        n = self.cleaned_data['num_questions']
        if not 1 <= n <= 20:
            raise forms.ValidationError('Choose between 1 and 20 questions.')
        return n

class TakeQuizForm(forms.Form):
    def __init__(self, questions, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for question in questions:
            self.fields[f'question_{question.id}'] = forms.CharField(
                label=question.question_text,
                widget=forms.Textarea(attrs={
                    'class': 'form-control',
                    'rows': 3
                }),
                required=False
            )
