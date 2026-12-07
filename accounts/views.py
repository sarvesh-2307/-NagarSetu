from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required

from .forms import CitizenRegistrationForm, CitizenProfileForm


# Citizen Registration
def register_view(request):

    if request.user.is_authenticated:
        return redirect('citizen_dashboard')

    if request.method == 'POST':

        form = CitizenRegistrationForm(request.POST)

        if form.is_valid():

            user = form.save()

            messages.success(
                request,
                "Registration successful! Please login."
            )

            return redirect('login')

    else:
        form = CitizenRegistrationForm()

    return render(
        request,
        'accounts/register.html',
        {'form': form}
    )


# Citizen Login
def login_view(request):

    if request.user.is_authenticated:
        return redirect('citizen_dashboard')

    if request.method == 'POST':

        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:

            if user.role == 'CITIZEN':

                login(request, user)

                return redirect('citizen_dashboard')

            messages.error(
                request,
                "This portal is only for citizens."
            )

        else:

            messages.error(
                request,
                "Invalid username or password."
            )

    return render(request, 'accounts/login.html')


# Citizen Logout
@require_POST
def logout_view(request):

    logout(request)

    messages.success(
        request,
        "You have been logged out successfully."
    )

    return redirect('login')


# Citizen Profile
@login_required
def profile_view(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    if request.method == 'POST':

        form = CitizenProfileForm(
            request.POST,
            request.FILES,
            instance=request.user
        )

        if form.is_valid():

            form.save()

            messages.success(
                request,
                "Profile updated successfully!"
            )

            return redirect('profile')

    else:

        form = CitizenProfileForm(
            instance=request.user
        )

    return render(
        request,
        'accounts/profile.html',
        {'form': form}
    )