# chatbot/urls.py
from django.urls import path

from . import views

app_name = "chatbot"

urlpatterns = [
    path('', views.GuidanceChatView.as_view(), name='home'),
]
