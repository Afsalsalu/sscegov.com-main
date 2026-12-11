from django import template

from web.models import Table_Accountsmaster

register = template.Library()


@register.simple_tag
def franchise_header(user):
    """Data for the shared centre header, limited to the signed-in user."""
    account = Table_Accountsmaster.objects.filter(user=user).first()
    return {
        "centre": getattr(user, "centre", None),
        "wallet_total": account.currentbalance if account else 0,
    }


@register.filter
def file_info(field):
    """Type and size of an uploaded file; size is None if the file is missing."""
    name = getattr(field, "name", "") or ""
    extension = name.rsplit(".", 1)[-1].upper() if "." in name else ""
    try:
        size = field.size
    except (OSError, ValueError):
        size = None
    return {"type": extension, "size": size}
