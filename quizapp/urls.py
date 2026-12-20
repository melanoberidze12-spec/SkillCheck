from django.urls import path

from . import views

urlpatterns = [
    path('create/', views.QuizCreateView.as_view(), name='quiz_create'),
    path('take/<int:quiz_id>/', views.TakeQuiz.as_view(), name='take_quiz'),
    path('<int:quiz_id>/', views.QuizPreview.as_view(), name='quiz_preview'),
    path('quizzes/', views.quizzes, name='quizzes'),
    path('<int:quiz_id>/attempts/', views.quiz_attempts, name='quiz_attempts'),
    path('my_attempts/', views.my_attempts, name='my_attempts'),
    path('attempt/<int:attempt_id>/', views.attempt, name='attempt'),
    path('attempt/<int:attempt_id>/practise/', views.practise_mistakes, name='practise_mistakes'),
    path('library/', views.library, name='library'),
    path('library/<int:doc_id>/delete/', views.delete_document, name='delete_document'),
    path('library/<int:doc_id>/page/<int:page>/', views.read_page, name='read_page'),
    path('library/<int:doc_id>/edit/', views.edit_document, name='edit_document'),
    path('past-exams/', views.past_exams, name='past_exams'),
    path('not_allowed/', views.not_allowed, name='not_allowed'),
]
