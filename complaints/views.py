from datetime import timedelta
import uuid

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from .models import Complaint, ComplaintHistory, ComplaintTask
from .services import (
    compute_priority,
    derive_segment_title,
    get_officers_for_departments,
    max_priority,
)
from departments.models import Department
from nlp_engine.classifier import predict_departments
from notifications.models import Notification


# Create New Complaint
@login_required
def create_complaint(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    if request.method == 'POST':

        posted_token = request.POST.get('submission_token', '')
        if posted_token:
            expected_token = request.session.pop('complaint_submission_token', None)
            if posted_token != expected_token:
                messages.info(request, 'This complaint was already submitted.')
                return redirect('complaints:list')

        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()
        location = request.POST.get('location', '').strip()
        image = request.FILES.get('image')

        if not title or not description or not location:
            messages.error(
                request,
                'Please fill all required fields.'
            )

        elif Complaint.objects.filter(
            citizen=request.user,
            original_description=description,
            location=location,
            created_at__gte=timezone.now() - timedelta(seconds=10),
        ).exists():
            messages.info(request, 'This complaint was already submitted.')
            return redirect('complaints:list')

        else:

            complaint_text = f"{title}\n{description}"

            # Multi-department NLP prediction
            prediction = predict_departments(complaint_text)

            detected_departments = prediction['departments']
            title_norm = title.lower().strip()
            review_segments = [
                seg for seg in prediction.get('review_segments', [])
                if seg.lower().strip() != title_norm
            ]

            codes = [item['department_code'] for item in detected_departments]
            dept_map = (
                {
                    d.code: d
                    for d in Department.objects.filter(
                        code__in=codes,
                        is_active=True
                    )
                }
                if codes
                else {}
            )

            department_objects = [
                (dept_map[item['department_code']], item)
                for item in detected_departments
                if item['department_code'] in dept_map
            ]

            officer_map = get_officers_for_departments(
                dept.id for dept, _ in department_objects
            )

            is_multi_submission = (
                len(department_objects) > 1
                or (len(department_objects) >= 1 and bool(review_segments))
            )

            with transaction.atomic():

                if not department_objects:
                    # Pure manual review fallback (single complaint)
                    complaint = Complaint.objects.create(
                        citizen=request.user,
                        title=title,
                        description=description,
                        original_description=description,
                        location=location,
                        image=image,
                        department=None,
                        assigned_officer=None,
                        predicted_category='',
                        nlp_confidence=0.0,
                        status='SUBMITTED',
                        priority=compute_priority(complaint_text),
                    )

                    ComplaintHistory.objects.create(
                        complaint=complaint,
                        previous_status=None,
                        new_status='SUBMITTED',
                        remarks=(
                            "Complaint submitted. "
                            "Manual department review required."
                        ),
                        changed_by=request.user
                    )

                    Notification.objects.create(
                        recipient=request.user,
                        title='Complaint Submitted - Review Required',
                        message=(
                            f'Your complaint "{title}" (#{complaint.id}) has been submitted. '
                            'It is awaiting manual department review.'
                        ),
                        notification_type='WARNING'
                    )

                    messages.warning(
                        request,
                        'Complaint submitted successfully. '
                        'Manual department review is required.'
                    )

                elif not is_multi_submission:
                    # Single-department complaint (backward-compatible flow)
                    department, item = department_objects[0]
                    officer = officer_map.get(department.id)
                    complaint = Complaint.objects.create(
                        citizen=request.user,
                        title=title,
                        description=description,
                        original_description=description,
                        location=location,
                        image=image,
                        department=department,
                        assigned_officer=officer,
                        predicted_category=department.code,
                        nlp_confidence=item['confidence'],
                        status='ASSIGNED',
                        priority=compute_priority(complaint_text),
                    )

                    ComplaintTask.objects.create(
                        complaint=complaint,
                        department=department,
                        assigned_officer=officer,
                        issue_title=f"{department.name} - {title}"[:200],
                        issue_description=description,
                        nlp_confidence=item['confidence'],
                        status='ASSIGNED'
                    )

                    ComplaintHistory.objects.create(
                        complaint=complaint,
                        previous_status=None,
                        new_status='ASSIGNED',
                        remarks=(
                            f"NLP identified 1 department(s): {department.name}."
                        ),
                        changed_by=request.user
                    )

                    Notification.objects.create(
                        recipient=request.user,
                        title='Complaint Submitted Successfully',
                        message=(
                            f'Your complaint #{complaint.id} "{title}" has been '
                            f'assigned to {department.name}.'
                        ),
                        notification_type='SUCCESS'
                    )

                    messages.success(
                        request,
                        f'Complaint #{complaint.id} submitted successfully and '
                        f'assigned to {department.name}.'
                    )

                else:
                    # Multi-issue submission: create one linked Complaint per department
                    group_id = uuid.uuid4()
                    shared_priority = compute_priority(description)
                    created_complaints = []
                    tasks_to_create = []

                    for department, item in department_objects:
                        segment_text = '; '.join(item.get('segments') or []) or description
                        officer = officer_map.get(department.id)
                        seg_title = derive_segment_title(
                            segment_text,
                            fallback_title=title,
                            department_name=department.name,
                        )
                        complaint = Complaint.objects.create(
                            citizen=request.user,
                            title=seg_title,
                            description=segment_text,
                            original_description=description,
                            submission_group=group_id,
                            location=location,
                            image=image,
                            department=department,
                            assigned_officer=officer,
                            predicted_category=department.code,
                            nlp_confidence=item['confidence'],
                            status='ASSIGNED',
                            priority=max_priority(
                                compute_priority(segment_text),
                                shared_priority,
                            ),
                        )
                        created_complaints.append((complaint, department, segment_text, item['confidence']))

                    # Only unclassifiable segments go to Manual Review as a separate item
                    if review_segments:
                        review_text = '; '.join(review_segments)
                        review_complaint = Complaint.objects.create(
                            citizen=request.user,
                            title=derive_segment_title(review_text, fallback_title=title),
                            description=review_text,
                            original_description=description,
                            submission_group=group_id,
                            location=location,
                            image=image,
                            department=None,
                            assigned_officer=None,
                            predicted_category='',
                            nlp_confidence=0.0,
                            status='SUBMITTED',
                            priority=compute_priority(review_text),
                        )
                        created_complaints.append((review_complaint, None, review_text, 0.0))

                    all_ids = [c.id for c, _, _, _ in created_complaints]
                    history_to_create = []

                    for complaint, department, segment_text, conf in created_complaints:
                        related_ids = ', '.join(
                            f"#{cid}" for cid in all_ids if cid != complaint.id
                        )
                        if department:
                            tasks_to_create.append(
                                ComplaintTask(
                                    complaint=complaint,
                                    department=department,
                                    assigned_officer=complaint.assigned_officer,
                                    issue_title=complaint.title,
                                    issue_description=segment_text,
                                    nlp_confidence=conf,
                                    status='ASSIGNED'
                                )
                            )
                            remarks = (
                                f"Created from a multi-issue submission. "
                                f"NLP identified department: {department.name}. "
                                f"Related complaints: {related_ids}."
                            )
                        else:
                            remarks = (
                                "Created from a multi-issue submission. "
                                "Manual department review required for this segment. "
                                f"Related complaints: {related_ids}."
                            )

                        history_to_create.append(
                            ComplaintHistory(
                                complaint=complaint,
                                previous_status=None,
                                new_status=complaint.status,
                                remarks=remarks,
                                changed_by=request.user
                            )
                        )

                    if tasks_to_create:
                        ComplaintTask.objects.bulk_create(tasks_to_create)
                    ComplaintHistory.objects.bulk_create(history_to_create)

                    id_summary = ', '.join(f"#{cid}" for cid in all_ids)
                    Notification.objects.create(
                        recipient=request.user,
                        title='Complaints Submitted Successfully',
                        message=(
                            f'Your submission was split into {len(all_ids)} '
                            f'separate complaint(s): {id_summary}.'
                        ),
                        notification_type='SUCCESS'
                    )

                    messages.success(
                        request,
                        f'Submitted successfully! Created {len(all_ids)} '
                        f'linked complaints: {id_summary}.'
                    )

            return redirect('citizen_dashboard')

    submission_token = uuid.uuid4().hex
    request.session['complaint_submission_token'] = submission_token
    return render(
        request,
        'complaints/create_complaint.html',
        {'submission_token': submission_token},
    )


# My Complaints
@login_required
def my_complaints(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    complaints = Complaint.objects.filter(
        citizen=request.user
    ).select_related(
        'department',
        'assigned_officer',
    ).prefetch_related(
        'tasks__department'
    ).order_by('-created_at')

    context = {
        'complaints': complaints,
        'total_complaints': complaints.count(),
    }

    return render(
        request,
        'complaints/my_complaints.html',
        context
    )


# Complaint Details
@login_required
def complaint_details(request, pk):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    complaint = get_object_or_404(
        Complaint.objects.select_related(
            'department',
            'assigned_officer',
            'citizen'
        ).prefetch_related(
            'tasks__department'
        ),
        id=pk,
        citizen=request.user
    )

    history = complaint.history.select_related(
        'changed_by'
    ).all()

    related_complaints = []
    if complaint.submission_group:
        related_complaints = list(
            Complaint.objects.filter(
                citizen=request.user,
                submission_group=complaint.submission_group,
            )
            .exclude(id=complaint.id)
            .select_related('department')
            .order_by('id')
        )

    context = {
        'complaint': complaint,
        'history': history,
        'related_complaints': related_complaints,
    }

    return render(
        request,
        'complaints/complaint_details.html',
        context
    )


# Complaint Group (all complaints from one multi-issue submission)
@login_required
def complaint_group(request, group_id):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    complaints = list(
        Complaint.objects.filter(
            citizen=request.user,
            submission_group=group_id,
        )
        .select_related('department', 'assigned_officer')
        .order_by('id')
    )
    if not complaints:
        raise Http404("Complaint group not found.")

    return render(
        request,
        'complaints/complaint_group.html',
        {
            'complaints': complaints,
            'group_id': group_id,
            'original_description': complaints[0].original_description or complaints[0].description,
        },
    )


# Complaint History
@login_required
def complaint_history(request):

    if request.user.role != 'CITIZEN':
        return redirect('login')

    complaints = Complaint.objects.filter(
        citizen=request.user
    ).select_related(
        'department',
        'assigned_officer',
    ).prefetch_related(
        'history',
        'tasks__department'
    ).order_by('-created_at')

    context = {
        'complaints': complaints,
        'total_complaints': complaints.count(),
    }

    return render(
        request,
        'complaints/complaint_history.html',
        context
    )
