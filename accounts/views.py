from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.views import LoginView
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from .forms import RegisterForm, LoginForm, ProfileForm

def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def register_view(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, _('Account created for %(email)s.') % {'email': user.email})
            return redirect('employees:home')
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form})

class CustomLoginView(LoginView):
    form_class = LoginForm
    template_name = 'accounts/login.html'
    redirect_authenticated_user = True
    def get_success_url(self):
        return reverse_lazy('employees:home')
    def form_valid(self, form):
        messages.success(self.request, _('Logged in successfully.'))
        return super().form_valid(form)

@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, _('You have been logged out.'))
    return redirect('accounts:login')

@login_required
def profile_view(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, _('Profile updated successfully.'))
            return redirect('accounts:profile')
    else:
        form = ProfileForm(instance=request.user)
    return render(request, 'accounts/profile.html', {'form': form})
