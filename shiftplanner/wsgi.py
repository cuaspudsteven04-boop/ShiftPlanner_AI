"""Entrada WSGI para ShiftPlanner AI."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "shiftplanner.settings")
application = get_wsgi_application()
