from django.test import TestCase

from chatbot.services import answer_question


class ChatbotGuidanceTests(TestCase):
    def test_guidance_covers_core_rules_and_prioritizes_postponement(self):
        cases = (
            ('How much is my salary deduction?', ('10%', '70%', '30%')),
            ('What are the loan eligibility rules?', ('6 months', 'ETB 300,000', '12–60')),
            ('How many months can I postpone?', ('3–12 months', 'queue position')),
            ('Does early settlement include interest?', ('principal only', 'No future/ongoing interest')),
        )
        for question, expected_text in cases:
            with self.subTest(question=question):
                answer = answer_question(question)
                for text in expected_text:
                    self.assertIn(text, answer)
