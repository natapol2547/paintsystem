"""Filter layers and live bakes: blends layers on the graphics card, and keeps the images made from them up to date."""
from .update import finish, mark_up_to_date, register, unregister, update_layer, warning
