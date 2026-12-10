"""Issue a numbered certificate, also to someone who has no student account yet.

    python manage.py issue_certificate --name "M. Sai Krishanth" --course "Robot Electronics" --date 2026-12-10

Prints the certificate number and the public verify link. --number pins a specific number (for certificates that
were printed before being entered); re-running with the same --number, name and course does nothing.
"""
import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from courses.models import CERT_NUMBER_RE, Certificate, Course, normalize_cert_number


class Command(BaseCommand):
    help = "Issue a numbered certificate by name (no account needed) or to an existing student username."

    def add_arguments(self, p):
        who = p.add_mutually_exclusive_group(required=True)
        who.add_argument("--name", help="Full name exactly as it should be printed")
        who.add_argument("--username", help="Existing student username")
        p.add_argument("--course", required=True,
                       help="Course title. Linked to the LMS course with that title if one exists, else printed as text")
        p.add_argument("--date", help="Issue date YYYY-MM-DD (default: today)")
        p.add_argument("--number", help="Use this certificate number, e.g. GNR-2026-0001 (default: next free number)")
        p.add_argument("--title", default="Certificate of Completion")
        p.add_argument("--achievement", default="", help="Optional, replaces 'successfully completed the course ...'")
        p.add_argument("--grade", default="")
        p.add_argument("--issued-by", help="Username of the staff member issuing it (default: shown as GNR Robotics)")

    def handle(self, *a, **o):
        try:
            issued_on = datetime.date.fromisoformat(o["date"]) if o["date"] else datetime.date.today()
        except ValueError:
            raise CommandError("--date must look like 2026-12-10")
        student = None
        if o["username"]:
            student = User.objects.filter(username=o["username"], role=User.Role.STUDENT).first()
            if not student:
                raise CommandError(f"No student with username {o['username']!r}")
        name = " ".join((o["name"] or "").split())
        course_title = " ".join(o["course"].split())
        course = Course.objects.filter(title__iexact=course_title).first()
        issued_by = None
        if o["issued_by"]:
            issued_by = User.objects.filter(username=o["issued_by"]).first()
            if not issued_by or not issued_by.is_staff_member:
                raise CommandError(f"--issued-by {o['issued_by']!r} is not an owner/instructor username")

        number = ""
        if o["number"]:
            number = normalize_cert_number(o["number"])
            m = CERT_NUMBER_RE.match(number)
            if not m:
                raise CommandError("--number must look like GNR-2026-0001")
            if int(m.group(1)) != issued_on.year:
                raise CommandError(f"--number year {m.group(1)} does not match the issue date {issued_on}")
            existing = Certificate.objects.filter(number=number).select_related("student", "course").first()
            if existing:
                if existing.recipient_name == (student.get_full_name() or student.username if student else name) \
                        and existing.course_label.lower() == course_title.lower():
                    self.stdout.write(f"Already issued: {existing.number} – {existing.recipient_name} – "
                                      f"{existing.course_label}. Nothing changed.")
                    return
                raise CommandError(f"{number} is already used by {existing.recipient_name} ({existing.course_label}).")

        cert = Certificate(student=student, student_name="" if student else name, course=course,
                           course_name="" if course else course_title, title=o["title"], achievement=o["achievement"],
                           grade=o["grade"], issued_on=issued_on, issued_by=issued_by, number=number)
        with transaction.atomic():
            cert.save()
        self.stdout.write(self.style.SUCCESS(
            f"Issued {cert.number} – {cert.recipient_name} – {cert.course_label} – {cert.issued_on:%d %b %Y}"))
        self.stdout.write(f"Verify: /verify/{cert.number}/   Print: /certificates/{cert.code}/")
