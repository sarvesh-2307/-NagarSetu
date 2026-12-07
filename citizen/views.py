from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required

from complaints.models import Complaint


@login_required
def dashboard_view(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    # Logged-in citizen complaints
    complaints = Complaint.objects.filter(
        citizen=request.user
    )

    # Statistics
    total_complaints = complaints.count()

    pending_complaints = complaints.filter(
        status__in=['SUBMITTED', 'ASSIGNED', 'REOPENED']
    ).count()

    resolved_complaints = complaints.filter(
        status='RESOLVED'
    ).count()

    in_progress_complaints = complaints.filter(
        status='IN_PROGRESS'
    ).count()

    # Latest 5 complaints
    recent_complaints = complaints.order_by(
        '-created_at'
    )[:5]

    context = {
        'total_complaints': total_complaints,
        'pending_complaints': pending_complaints,
        'resolved_complaints': resolved_complaints,
        'in_progress_complaints': in_progress_complaints,
        'recent_complaints': recent_complaints,
    }

    return render(
        request,
        'citizen/dashboard.html',
        context
    )