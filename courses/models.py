import re
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from . import uploads, validators

User = settings.AUTH_USER_MODEL


class Course(models.Model):
    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    description = models.TextField(blank=True)
    thumbnail = models.ImageField(upload_to="courses/thumbs/", blank=True)
    level = models.CharField(max_length=20, choices=Level.choices, default=Level.BEGINNER)
    age_group = models.CharField(max_length=50, blank=True, help_text="e.g. Grades 5-8")
    is_published = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="courses_created")
    instructors = models.ManyToManyField(User, blank=True, related_name="courses_teaching",
                                         limit_choices_to={"role": "instructor"})
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:200] or "course"
            slug, n = base, 2
            while Course.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("course_detail", args=[self.slug])

    def can_view(self, user):
        """Students: published + enrolled. School admins: courses their school's students are in. Staff: all."""
        if not user.is_authenticated:
            return False
        if user.is_owner or user.is_instructor:
            return True
        if user.is_school_admin:
            return bool(user.school_id) and self.enrollments.filter(student__school_id=user.school_id).exists()
        return self.is_published and self.enrollments.filter(student=user).exists()

    def can_manage(self, user):
        return user.is_authenticated and (
            user.is_owner or (user.is_instructor and (self.created_by_id == user.id or self.instructors.filter(pk=user.pk).exists()))
        )

    def __str__(self):
        return self.title


class Enrollment(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("student", "course")


class Lesson(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    video_url = models.URLField(blank=True, help_text="YouTube / Vimeo link (recommended: saves server bandwidth)")
    video_file = models.FileField(upload_to=uploads.lesson_video, max_length=255, blank=True, help_text="Or upload an MP4 file")
    bunny_video_id = models.CharField(max_length=64, blank=True, help_text="Bunny Stream video GUID (set by the uploader)")
    content = models.TextField(blank=True, help_text="Notes / instructions shown below the video")
    attachment = models.FileField(upload_to=uploads.lesson_attachment, max_length=255, blank=True,
                                  validators=[validators.attachment_extension], help_text="Worksheet, code, PDF…")
    duration_minutes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def embed_url(self):
        """Turn a YouTube/Vimeo link into an embeddable player URL."""
        url = self.video_url or ""
        m = re.search(r"(?:youtube\.com/(?:watch\?v=|embed/|shorts/)|youtu\.be/)([\w-]{11})", url)
        if m:
            return f"https://www.youtube-nocookie.com/embed/{m.group(1)}?rel=0"
        m = re.search(r"vimeo\.com/(?:video/)?(\d+)", url)
        if m:
            return f"https://player.vimeo.com/video/{m.group(1)}"
        return url

    def bunny_embed_url(self):
        """Signed Bunny Stream player URL (empty when the lesson has no Bunny video)."""
        from .bunny import embed_url
        return embed_url(self.bunny_video_id)

    def __str__(self):
        return f"{self.course} – {self.title}"


class LessonProgress(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="lesson_progress")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="progress")
    completed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("student", "lesson")


class Quiz(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="quizzes")
    lesson = models.ForeignKey(Lesson, null=True, blank=True, on_delete=models.SET_NULL, related_name="quizzes",
                               help_text="Optional: attach the quiz after a specific lesson")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    pass_percentage = models.PositiveIntegerField(default=50)
    time_limit_minutes = models.PositiveIntegerField(default=0, help_text="0 = no limit")
    max_attempts = models.PositiveIntegerField(default=0, help_text="0 = unlimited")

    class Reveal(models.TextChoices):
        FINAL = "final", "After the student passes or uses their last attempt"
        ALWAYS = "always", "After every attempt"
        NEVER = "never", "Never (students only see their score)"

    reveal_answers = models.CharField("Show correct answers", max_length=10, choices=Reveal.choices,
                                      default=Reveal.FINAL)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "quizzes"

    def __str__(self):
        return self.title


class Question(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    text = models.TextField()
    image = models.ImageField(upload_to=uploads.quiz_image, blank=True, validators=[validators.image_size])
    marks = models.PositiveIntegerField(default=1)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.text[:80]


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(max_length=300)
    is_correct = models.BooleanField(default=False)

    def __str__(self):
        return self.text


class QuizAttempt(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="quiz_attempts")
    score = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    answers = models.JSONField(default=dict)  # {question_id: [choice_ids]}
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_late = models.BooleanField(default=False, help_text="Submitted after the time limit: scored 0")

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["student", "quiz"])]

    @property
    def percent(self):
        return round(self.score * 100 / self.total) if self.total else 0

    @property
    def passed(self):
        return self.percent >= self.quiz.pass_percentage


class QuizStart(models.Model):
    """When a student opened a quiz. The server times the quiz from here, so refreshing the page doesn't reset the
    clock, and the row doubles as a per-student lock so double/parallel submits can't exceed max_attempts."""
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="starts")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="quiz_starts")
    started_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("quiz", "student")


class Doubt(models.Model):
    class Category(models.TextChoices):
        CONCEPT = "concept", "Concept / theory"
        CODE = "code", "Code & programming"
        CIRCUIT = "circuit", "Circuit & wiring"
        KIT = "kit", "Kit / parts / hardware"
        ASSIGNMENT = "assignment", "Assignment / project"
        OTHER = "other", "Something else"

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="doubts")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.CASCADE, related_name="doubts",
                               help_text="Leave empty for a general robotics doubt")
    lesson = models.ForeignKey(Lesson, null=True, blank=True, on_delete=models.SET_NULL, related_name="doubts")
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.CONCEPT, db_index=True)
    title = models.CharField(max_length=200)
    body = models.TextField()
    image = models.ImageField(upload_to=uploads.doubt_image, blank=True, validators=[validators.image_size], help_text="Photo of your circuit / code / robot")
    is_private = models.BooleanField(default=False, help_text="Only instructors can see a private doubt")
    is_resolved = models.BooleanField(default=False, db_index=True)
    has_staff_reply = models.BooleanField(default=False, db_index=True)
    me_too = models.ManyToManyField(User, blank=True, related_name="doubts_me_too")
    # "New answer" badge: an instructor replied after the student last opened the doubt.
    last_staff_reply_at = models.DateTimeField(null=True, blank=True)
    student_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["is_resolved", "-updated_at"]

    CATEGORY_ICONS = {"concept": "bi-lightbulb", "code": "bi-code-slash", "circuit": "bi-lightning-charge",
                      "kit": "bi-tools", "assignment": "bi-journal-check", "other": "bi-question-circle"}

    @property
    def category_icon(self):
        return self.CATEGORY_ICONS.get(self.category, "bi-question-circle")

    @property
    def status(self):
        if self.is_resolved:
            return "resolved"
        return "answered" if self.has_staff_reply else "open"

    @property
    def has_new_answer(self):
        return bool(self.last_staff_reply_at and (not self.student_seen_at or self.student_seen_at < self.last_staff_reply_at))

    def get_status_display(self):
        return {"resolved": "Resolved", "answered": "Answered", "open": "Waiting for answer"}[self.status]

    def __str__(self):
        return self.title


def unread_answers(user):
    """The student's doubts with an instructor reply they haven't opened yet."""
    return user.doubts.filter(last_staff_reply_at__isnull=False).filter(
        models.Q(student_seen_at__isnull=True) | models.Q(student_seen_at__lt=models.F("last_staff_reply_at")))


class DoubtReply(models.Model):
    doubt = models.ForeignKey(Doubt, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)  # answers stay if the author is deleted
    body = models.TextField()
    image = models.ImageField(upload_to=uploads.reply_image, blank=True, validators=[validators.image_size])
    is_accepted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


CERT_NUMBER_RE = re.compile(r"^GNR-(\d{4})-(\d{4,})$")


def normalize_cert_number(value):
    """'  gnr-2026-0001 ' -> 'GNR-2026-0001' (what people type into the verify box)."""
    return re.sub(r"\s+", "", value or "").upper()


class Certificate(models.Model):
    # PROTECT: a student with certificates can't be deleted (deactivate instead), so /verify/ links keep working.
    # student is optional: certificates can also be issued by name to people who have no account yet.
    student = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="certificates")
    student_name = models.CharField(max_length=150, blank=True,
                                    help_text="Name printed on the certificate when there is no student account")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="certificates")
    course_name = models.CharField(max_length=200, blank=True,
                                   help_text="Course name to print when the course is not on the LMS")
    title = models.CharField(max_length=200, default="Certificate of Completion")
    achievement = models.CharField(max_length=300, blank=True,
                                   help_text="e.g. 'successfully completed Robotics Level 1' or 'won 1st place in RoboRace'")
    grade = models.CharField(max_length=20, blank=True)
    issued_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="certificates_issued")
    issued_on = models.DateField(default=timezone.localdate)
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # Human certificate number, printed on the certificate and used on the public /verify/ page: GNR-<year>-<seq>.
    number = models.CharField(max_length=20, unique=True, editable=False)

    class Meta:
        ordering = ["-issued_on", "-id"]

    @property
    def short_code(self):
        return self.number

    @property
    def recipient_name(self):
        if self.student_id:
            return self.student.get_full_name() or self.student.username
        return self.student_name

    @property
    def course_label(self):
        return self.course.title if self.course_id else self.course_name

    @classmethod
    def next_number(cls, year):
        prefix = f"GNR-{year}-"
        seqs = [int(m.group(2)) for n in cls.objects.filter(number__startswith=prefix).values_list("number", flat=True)
                if (m := CERT_NUMBER_RE.match(n))]
        return f"{prefix}{max(seqs, default=0) + 1:04d}"

    def save(self, *args, **kwargs):
        if self.number:
            return super().save(*args, **kwargs)
        from django.db import IntegrityError, transaction
        year = self.issued_on.year if self.issued_on else timezone.localdate().year
        for attempt in range(5):  # two staff issuing at the same moment: retry with the next free number
            self.number = self.next_number(year)
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if attempt == 4 or not Certificate.objects.filter(number=self.number).exists():
                    raise
                self.pk = None

    def __str__(self):
        return f"{self.number} {self.title} – {self.recipient_name}"
