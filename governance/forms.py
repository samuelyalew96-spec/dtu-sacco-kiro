from django import forms

from governance.models import GovernanceRecord


class GovernanceRecordForm(forms.ModelForm):
    class Meta:
        model = GovernanceRecord
        fields = ('title', 'meeting_date', 'resolution_type', 'summary')
        widgets = {
            'meeting_date': forms.DateInput(attrs={'type': 'date'}),
            'summary': forms.Textarea(attrs={'rows': 4}),
        }
