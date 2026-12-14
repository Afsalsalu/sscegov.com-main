from django.db import migrations

from web.online_class_media import parse_youtube_id


def backfill(apps, schema_editor):
    """Existing links that are valid YouTube URLs become youtube classes.
    class_video_link is left untouched; unrecognised links stay legacy (video_type '')."""
    OnlineClass = apps.get_model("web", "OnlineClass")
    for oc in OnlineClass.objects.exclude(class_video_link__isnull=True).exclude(class_video_link=""):
        video_id = parse_youtube_id(oc.class_video_link)
        if video_id and not oc.video_type:
            OnlineClass.objects.filter(pk=oc.pk).update(video_type="youtube", youtube_video_id=video_id)


class Migration(migrations.Migration):
    dependencies = [("web", "0015_onlineclass_video_sources")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
