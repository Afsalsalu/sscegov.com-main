from django.db import migrations, models


def add_thumbnail_column(apps, schema_editor):
    """Add the column only where it is missing; some databases already have it."""
    OnlineClass = apps.get_model("web", "OnlineClass")
    table = OnlineClass._meta.db_table
    with schema_editor.connection.cursor() as cursor:
        columns = {
            column.name
            for column in schema_editor.connection.introspection.get_table_description(cursor, table)
        }
    if "thumbnail" in columns:
        return
    field = models.ImageField(upload_to="media/", blank=True, null=True)
    field.set_attributes_from_name("thumbnail")
    schema_editor.add_field(OnlineClass, field)


class Migration(migrations.Migration):

    dependencies = [("web", "0010_banner")]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                # Reversing leaves the column in place so no thumbnails are lost.
                migrations.RunPython(add_thumbnail_column, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="onlineclass",
                    name="thumbnail",
                    field=models.ImageField(blank=True, null=True, upload_to="media/"),
                ),
            ],
        ),
    ]
