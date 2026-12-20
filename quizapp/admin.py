from django.contrib import admin

from .models import Attempt, Question, Quiz, UserResponse


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ('topic', 'creator', 'difficulty', 'language', 'num_questions', 'created_at')
    list_filter = ('difficulty', 'language')
    search_fields = ('topic', 'focus_area')
    inlines = [QuestionInline]


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ('quiz', 'user', 'score', 'max_score', 'submitted_at')


admin.site.register(UserResponse)
