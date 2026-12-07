from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from departments.models import Department
from notifications.models import Notification
from .models import Complaint, ComplaintHistory

User = get_user_model()


class CreateComplaintIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="citizen1",
            password="password123",
            role="CITIZEN",
        )
        self.other_user = User.objects.create_user(
            username="citizen2",
            password="password123",
            role="CITIZEN",
        )
        self.client.force_login(self.user)

        self.elec = Department.objects.create(name="Electrical Department", code="ELEC", is_active=True)
        self.sani = Department.objects.create(name="Sanitation Department", code="SANI", is_active=True)
        self.water = Department.objects.create(name="Water Department", code="WATER", is_active=True)
        self.road = Department.objects.create(name="Road Maintenance Department", code="ROAD", is_active=True)

        self.elec_officer = User.objects.create_user(
            username="officer_elec",
            password="password123",
            role="OFFICER",
            department=self.elec,
        )
        self.road_officer = User.objects.create_user(
            username="officer_road",
            password="password123",
            role="OFFICER",
            department=self.road,
        )
        self.sani_officer = User.objects.create_user(
            username="officer_sani",
            password="password123",
            role="OFFICER",
            department=self.sani,
        )
        self.url = reverse("complaints:create")

    def test_screenshot_6_hinglish_creates_two_linked_complaints_with_officers(self):
        text = "road me gaada h sath me light bhi band h 2 dino se to bhut sare accident horhe h"
        response = self.client.post(
            self.url,
            {"title": "road hole", "description": text, "location": "Sector 2"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)

        complaints = list(Complaint.objects.order_by("id"))
        self.assertEqual(len(complaints), 2)
        by_code = {c.department.code: c for c in complaints}
        self.assertEqual(set(by_code.keys()), {"ROAD", "ELEC"})

        self.assertEqual(by_code["ROAD"].assigned_officer, self.road_officer)
        self.assertEqual(by_code["ELEC"].assigned_officer, self.elec_officer)
        self.assertEqual(by_code["ROAD"].priority, "HIGH")
        self.assertEqual(by_code["ELEC"].priority, "HIGH")
        self.assertIsNotNone(by_code["ROAD"].submission_group)
        self.assertEqual(by_code["ROAD"].submission_group, by_code["ELEC"].submission_group)

    def test_screenshot_5_english_creates_two_linked_complaints_with_officers(self):
        text = (
            "street light is not working since 2 days and "
            "one pathole on road due to this multiple accident can occur"
        )
        response = self.client.post(
            self.url,
            {"title": "street light", "description": text, "location": "Sector 5"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)

        complaints = list(Complaint.objects.order_by("id"))
        self.assertEqual(len(complaints), 2)
        by_code = {c.department.code: c for c in complaints}
        self.assertEqual(set(by_code.keys()), {"ELEC", "ROAD"})
        self.assertEqual(by_code["ELEC"].assigned_officer, self.elec_officer)
        self.assertEqual(by_code["ROAD"].assigned_officer, self.road_officer)

        detail_resp = self.client.get(reverse("complaints:detail", args=[by_code["ELEC"].id]))
        self.assertContains(detail_resp, "Electrical Department")
        self.assertContains(detail_resp, self.elec_officer.username)
        self.assertContains(detail_resp, f"#{by_code['ROAD'].id}")
        self.assertNotContains(detail_resp, "Manual Review Required")

        group_resp = self.client.get(
            reverse("complaints:group", args=[by_code["ELEC"].submission_group])
        )
        self.assertEqual(group_resp.status_code, 200)
        self.assertContains(group_resp, "Electrical Department")
        self.assertContains(group_resp, "Road Maintenance Department")

    def test_single_complaint_flow(self):
        response = self.client.post(self.url, {
            "title": "Street light issue",
            "description": "Street light is not working near my house.",
            "location": "Sector 5",
        })
        self.assertRedirects(response, reverse("citizen_dashboard"), fetch_redirect_response=False)

        complaint = Complaint.objects.get()
        self.assertEqual(complaint.status, "ASSIGNED")
        self.assertEqual(complaint.department, self.elec)
        self.assertEqual(complaint.assigned_officer, self.elec_officer)
        self.assertEqual(complaint.tasks.count(), 1)
        self.assertEqual(ComplaintHistory.objects.filter(complaint=complaint).count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(), 1)

    def test_double_submit_idempotency(self):
        get_resp = self.client.get(self.url)
        token = get_resp.context["submission_token"]
        payload = {
            "title": "Street light issue",
            "description": "Street light is not working near my house.",
            "location": "Sector 5",
            "submission_token": token,
        }
        self.client.post(self.url, payload)
        self.client.post(self.url, payload)
        self.assertEqual(Complaint.objects.count(), 1)

    def test_multi_complaint_different_departments_and_missing_officer_fallback(self):
        response = self.client.post(self.url, {
            "title": "Multiple area issues",
            "description": (
                "1. Street light is not working.\n"
                "2. Garbage is not collected for 3 days.\n"
                "3. Water pipeline is leaking."
            ),
            "location": "Main Road",
        })
        self.assertEqual(response.status_code, 302)

        complaints = list(Complaint.objects.order_by("id"))
        self.assertEqual(len(complaints), 3)
        by_code = {c.department.code: c for c in complaints}
        self.assertEqual(set(by_code.keys()), {"ELEC", "SANI", "WATER"})
        self.assertEqual(by_code["ELEC"].assigned_officer, self.elec_officer)
        self.assertEqual(by_code["SANI"].assigned_officer, self.sani_officer)
        self.assertIsNone(by_code["WATER"].assigned_officer)

    def test_multi_complaint_same_department_creates_one_complaint(self):
        self.client.post(self.url, {
            "title": "Power problems",
            "description": "Street light is not working. Also transformer is making noise.",
            "location": "Block B",
        })
        self.assertEqual(Complaint.objects.count(), 1)

    def test_partial_manual_review_splits_only_bad_segment_to_review(self):
        self.client.post(self.url, {
            "title": "Mixed complaint",
            "description": "Street light is not working. Also xyzzy plugh blarg.",
            "location": "Block C",
        })
        complaints = list(Complaint.objects.order_by("id"))
        self.assertEqual(len(complaints), 2)
        assigned = [c for c in complaints if c.status == "ASSIGNED"]
        review = [c for c in complaints if c.status == "SUBMITTED"]
        self.assertEqual(len(assigned), 1)
        self.assertEqual(len(review), 1)
        self.assertEqual(assigned[0].department, self.elec)
        self.assertIsNone(review[0].department)

    def test_vague_complaint_goes_to_manual_review(self):
        self.client.post(self.url, {
            "title": "General query",
            "description": "Please look into this matter soon.",
            "location": "Ward 2",
        })
        complaint = Complaint.objects.get()
        self.assertEqual(complaint.status, "SUBMITTED")
        self.assertIsNone(complaint.department)

    def test_urls_redirects_and_permissions(self):
        c = Complaint.objects.create(
            citizen=self.user,
            title="Test",
            description="Street light not working",
            location="Sector 1",
            department=self.elec,
            status="ASSIGNED",
        )
        # Named routes resolve & return 200
        for name in ["complaints:list", "complaints:create", "complaints:history", "citizen_dashboard"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("complaints:detail", args=[c.id])).status_code, 200)

        # Legacy URLs 301-redirect to new URLs
        resp_old_list = self.client.get("/complaints/my-complaints/")
        self.assertEqual(resp_old_list.status_code, 301)
        self.assertEqual(resp_old_list["Location"], reverse("complaints:list"))

        resp_old_detail = self.client.get(f"/complaints/details/{c.id}/")
        self.assertEqual(resp_old_detail.status_code, 301)
        self.assertEqual(resp_old_detail["Location"], reverse("complaints:detail", args=[c.id]))

        # Another user gets 404 on detail (never leaks existence)
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(reverse("complaints:detail", args=[c.id])).status_code, 404)
