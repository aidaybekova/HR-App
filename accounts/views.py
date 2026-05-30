from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.views import LoginView
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from .forms import RegisterForm, LoginForm


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def register_view(request):
    """
    Create a new user account. HR-Admin-only — this is an internal HR
    system, so public self-registration is not allowed (it would let
    anyone reach the employee directory). HR stays logged in as
    themselves; the new account is not auto-logged-in.
    """
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                _('Account created for %(email)s.') % {'email': user.email},
            )
            return redirect('employees:home')
    else:
        form = RegisterForm()

    return render(request, 'accounts/register.html', {'form': form})


class CustomLoginView(LoginView):
    """Custom login view using our LoginForm and template."""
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
    """Handle user logout. POST-only to prevent forced logout via CSRF."""
    logout(request)
    messages.info(request, _('You have been logged out.'))
    return redirect('accounts:login')


@login_required
def profile_view(request):
    """Show the logged-in user's profile."""
    return render(request, 'accounts/profile.html')