from django import forms

from ..models import Category, EmployerProfile, Job, PortfolioItem, WorkProfile


class WorkProfileForm(forms.ModelForm):
    categories = forms.ModelMultipleChoiceField(
        queryset=Category.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='Work areas',
    )

    class Meta:
        model = WorkProfile
        fields = ['headline', 'bio', 'categories']
        widgets = {
            'headline': forms.TextInput(attrs={'maxlength': 160}),
            'bio': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['categories'].queryset = Category.objects.all()


class PortfolioItemForm(forms.ModelForm):
    class Meta:
        model = PortfolioItem
        fields = ['title', 'description', 'file']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}


class EmployerProfileForm(forms.ModelForm):
    class Meta:
        model = EmployerProfile
        fields = ['company_name', 'industry', 'location', 'website']


class JobPostForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = ['title', 'category', 'description', 'skills', 'location', 'workplace', 'deadline']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 5}),
            'deadline': forms.DateInput(attrs={'type': 'date'}),
        }
