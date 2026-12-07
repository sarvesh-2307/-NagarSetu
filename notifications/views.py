from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required

from .models import Notification


# Citizen Notifications
@login_required
def notification_list(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    notifications = Notification.objects.filter(
        recipient=request.user
    ).order_by('-created_at')

    unread_count = notifications.filter(
        is_read=False
    ).count()

    context = {
        'notifications': notifications,
        'unread_count': unread_count,
        'total_notifications': notifications.count(),
    }

    return render(
        request,
        'notifications/notification_list.html',
        context
    )


# Mark Notification as Read
@login_required
def mark_as_read(request, notification_id):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    notification = get_object_or_404(
        Notification,
        id=notification_id,
        recipient=request.user
    )

    notification.is_read = True
    notification.save(update_fields=['is_read'])

    return redirect('notification_list')


# Mark All Notifications as Read
@login_required
def mark_all_as_read(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    if request.method == 'POST':

        Notification.objects.filter(
            recipient=request.user,
            is_read=False
        ).update(is_read=True)

    return redirect('notification_list')