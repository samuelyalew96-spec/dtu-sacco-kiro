from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from chatbot.services import answer_question


class GuidanceChatView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'chatbot/chat.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        question = self.request.GET.get('q', '').strip()
        context['question'] = question
        context['answer'] = answer_question(question) if question else ''
        return context

    def post(self, request, *args, **kwargs):
        question = request.POST.get('question', '').strip()
        context = self.get_context_data(**kwargs)
        context['question'] = question
        context['answer'] = answer_question(question)
        return self.render_to_response(context)
