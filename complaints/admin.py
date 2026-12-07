from django.contrib import admin
from .models import Complaint, ComplaintHistory, ComplaintTask


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'title',
        'citizen',
        'department',
        'status',
        'priority',
        'created_at'
    )

    list_filter = ('status', 'priority', 'department')

    search_fields = ('title', 'description')


@admin.register(ComplaintHistory)
class ComplaintHistoryAdmin(admin.ModelAdmin):

    list_display = (
        'complaint',
        'previous_status',
        'new_status',
        'changed_by',
        'created_at'
    )


@admin.register(ComplaintTask)
class ComplaintTaskAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'complaint',
        'issue_title',
        'department',
        'assigned_officer',
        'status',
        'created_at'
    )

    list_filter = ('status', 'department')

    search_fields = ('issue_title', 'issue_description')