
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def number_existing(apps, schema_editor):
    """Give every certificate issued before numbering existed a GNR-<year>-<seq> number, oldest first."""
    Certificate = apps.get_model("courses", "Certificate")
    seq = {}
    for c in Certificate.objects.order_by("issued_on", "id"):
        y = c.issued_on.year
        seq[y] = seq.get(y, 0) + 1
        c.number = f"GNR-{y}-{seq[y]:04d}"
        c.save(update_fields=["number"])


class Migration(migrations.Migration):

    dependencies = [
        ("courses", "0004_launch_hardening"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="certificate",
            name="student",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="certificates", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="certificate",
            name="student_name",
            field=models.CharField(blank=True, help_text="Name printed on the certificate when there is no student account",
                                   max_length=150),
        ),
        migrations.AddField(
            model_name="certificate",
            name="course_name",
            field=models.CharField(blank=True, help_text="Course name to print when the course is not on the LMS",
                                   max_length=200),
        ),
        migrations.AddField(
            model_name="certificate",
            name="number",
            field=models.CharField(editable=False, max_length=20, null=True, unique=True),
        ),
        migrations.RunPython(number_existing, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="certificate",
            name="number",
            field=models.CharField(editable=False, max_length=20, unique=True),
        ),
    ]
