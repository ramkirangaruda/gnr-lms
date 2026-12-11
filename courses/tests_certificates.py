import datetime
import io

from django.core.management import CommandError, call_command
from django.test import TestCase

from accounts.models import User
from courses.models import Certificate, Course


def issue(*args):
    out = io.StringIO()
    call_command("issue_certificate", *args, stdout=out)
    return out.getvalue()


class CertificateNumberTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("boss", password="pw123456", role="owner")
        cls.student = User.objects.create_user("kid1", password="pw123456", role="student",
                                               student_type="in_house", first_name="Asha", last_name="Rao")

    def test_numbers_are_sequential_per_year_and_unique(self):
        a = Certificate.objects.create(student=self.student, issued_on=datetime.date(2026, 12, 1))
        b = Certificate.objects.create(student_name="Ravi", issued_on=datetime.date(2026, 12, 2))
        c = Certificate.objects.create(student_name="Ravi", issued_on=datetime.date(2027, 1, 2))
        self.assertEqual([a.number, b.number, c.number], ["GNR-2026-0001", "GNR-2026-0002", "GNR-2027-0001"])
        b.save()  # re-saving keeps the number
        self.assertEqual(Certificate.objects.get(pk=b.pk).number, "GNR-2026-0002")

    def test_command_issues_by_name_without_account(self):
        Course.objects.create(title="Robot Electronics")
        out = issue("--name", "M.  Sai Krishanth", "--course", "robot electronics", "--date", "2026-12-10")
        self.assertIn("GNR-2026-0001", out)
        cert = Certificate.objects.get()
        self.assertIsNone(cert.student)
        self.assertEqual(cert.recipient_name, "M. Sai Krishanth")
        self.assertEqual(cert.course.title, "Robot Electronics")  # linked to the existing course
        issue("--name", "M. Sai Krishanth", "--course", "Scratch Game Development", "--date", "2026-12-10")
        cert2 = Certificate.objects.get(number="GNR-2026-0002")
        self.assertIsNone(cert2.course)
        self.assertEqual(cert2.course_label, "Scratch Game Development")

    def test_command_pinned_number_is_idempotent_and_guarded(self):
        args = ["--name", "M. Sai Krishanth", "--course", "Robot Electronics", "--date", "2026-12-10",
                "--number", "gnr-2026-0001"]
        issue(*args)
        self.assertIn("Already issued", issue(*args))
        self.assertEqual(Certificate.objects.count(), 1)
        with self.assertRaises(CommandError):
            issue("--name", "Someone Else", "--course", "Robot Electronics", "--date", "2026-12-10",
                  "--number", "GNR-2026-0001")
        with self.assertRaises(CommandError):
            issue("--name", "X", "--course", "Y", "--date", "2026-12-10", "--number", "GNR-2025-0009")
        with self.assertRaises(CommandError):
            issue("--name", "X", "--course", "Y", "--number", "ABC")
        # the automatic sequence continues after a pinned number
        issue("--name", "X", "--course", "Y", "--date", "2026-12-11")
        self.assertTrue(Certificate.objects.filter(number="GNR-2026-0002").exists())

    def test_public_verify_by_number(self):
        issue("--name", "M. Sai Krishanth", "--course", "Scratch Game Development", "--date", "2026-12-10")
        cert = Certificate.objects.get()
        for url in ["/verify/GNR-2026-0001/", "/verify/gnr-2026-0001/", "/verify/?number=+gnr-2026-0001+",
                    f"/verify/{cert.code}/"]:
            r = self.client.get(url)
            self.assertContains(r, "Genuine certificate", msg_prefix=url)
            self.assertContains(r, "M. Sai Krishanth")
            self.assertContains(r, "Scratch Game Development")
            self.assertContains(r, "10 December 2026")
        r = self.client.get("/verify/GNR-2026-0099/")
        self.assertContains(r, "Certificate not found")
        self.assertContains(r, "GNR-2026-0099")
        r = self.client.get("/verify/")
        self.assertContains(r, "Verify my certificate")
        self.assertContains(r, 'id="qr-start"')  # scan with camera / upload photo
        self.assertContains(r, "verify-scan")
        self.assertContains(r, "jsQR.min.js")
        self.assertNotContains(r, "Certificate not found")
        self.assertContains(self.client.get("/verify/?number=<script>"), "Certificate not found")
        # the public home page offers the lookup at the top, without logging in
        home = self.client.get("/").content.decode()
        self.assertIn('action="/verify/"', home)
        self.assertIn('href="/verify/#scan"', home)
        self.assertLess(home.index("Verify my certificate"), home.index("hero-dark"))

    def test_staff_form_issues_by_name_and_page_shows_number_and_qr(self):
        self.client.force_login(self.owner)
        r = self.client.post("/certificates/issue/", {"title": "Certificate of Completion", "course_name": "Robot Electronics",
                                                      "issued_on": "2026-12-10", "usernames": "kid1",
                                                      "names": "M. Sai Krishanth\nm. sai krishanth\n  Priya  K \n"})
        self.assertRedirects(r, "/certificates/")
        self.assertEqual(sorted(Certificate.objects.values_list("number", flat=True)),
                         ["GNR-2026-0001", "GNR-2026-0002", "GNR-2026-0003"])
        cert = Certificate.objects.get(student_name="M. Sai Krishanth")
        r = self.client.get(f"/certificates/{cert.code}/")
        self.assertContains(r, cert.number)
        self.assertContains(r, "<svg")
        self.assertContains(r, f"/verify/{cert.number}/")
        self.assertContains(r, "Robot Electronics")
        self.assertContains(self.client.get("/certificates/?q=" + cert.number), "M. Sai Krishanth")

    def test_form_requires_a_recipient(self):
        self.client.force_login(self.owner)
        r = self.client.post("/certificates/issue/", {"title": "T", "course_name": "C", "issued_on": "2026-12-10"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Certificate.objects.count(), 0)

    def test_name_only_certificate_hidden_from_students(self):
        cert = Certificate.objects.create(student_name="M. Sai Krishanth", course_name="Robot Electronics")
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(f"/certificates/{cert.code}/").status_code, 403)
        self.assertNotContains(self.client.get("/certificates/"), "M. Sai Krishanth")
